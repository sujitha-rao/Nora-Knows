/** A live voice and camera session with GPT-Live over WebRTC. */

import { ApiError, type Turn } from "./api";

export type LiveState = "off" | "connecting" | "on";

export interface LiveHandlers {
  onState: (state: LiveState, reason?: string) => void;
  onSpeech: (role: "user" | "nora", delta: string) => void;
  onTool: (name: string, args: string) => Promise<object>;
  onAudio: (stream: MediaStream) => void;
}

type Connect = (sdp: string, history: Turn[]) => Promise<{ sdp: string; max_seconds: number }>;

const ENDINGS: Record<string, string> = {
  expired: "The conversation reached its time limit.",
  content: "OpenAI ended the conversation for safety reasons.",
  connection_lost: "The connection dropped. Press Talk to start again.",
};

export class LiveSession {
  private peer?: RTCPeerConnection;
  private channel?: RTCDataChannel;
  private microphone?: MediaStream;
  private videoSender?: RTCRtpSender;
  private done = new Set<string>();
  private pending = 0;
  private owed = false; // results were sent and the backend still has to be resumed
  private busy = false; // the backend turn that asked for the tool has not finished
  private timer?: ReturnType<typeof setTimeout>;
  private ended = false;

  constructor(
    private connect: Connect,
    private handlers: LiveHandlers,
  ) {}

  async start(history: Turn[]) {
    this.handlers.onState("connecting");
    try {
      this.microphone = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (this.ended) return this.release();
      const peer = (this.peer = new RTCPeerConnection());
      peer.ontrack = ({ streams, track }) => this.handlers.onAudio(streams[0] ?? new MediaStream([track]));
      peer.onconnectionstatechange = () => {
        if (peer.connectionState === "failed") this.finish(ENDINGS.connection_lost);
      };
      for (const track of this.microphone.getAudioTracks()) peer.addTrack(track, this.microphone);
      // Reserve the video line now, so the camera can start later without reconnecting.
      this.videoSender = peer.addTransceiver("video", { direction: "sendonly" }).sender;
      this.channel = peer.createDataChannel("oai-events");
      this.channel.onmessage = ({ data }) => void this.receive(JSON.parse(data));
      this.channel.onclose = () => this.finish();

      await peer.setLocalDescription(await peer.createOffer());
      await gathered(peer);
      const reply = await this.connect(peer.localDescription!.sdp, history);
      if (this.ended) return;
      await peer.setRemoteDescription({ type: "answer", sdp: reply.sdp });
      this.timer = setTimeout(() => this.stop(ENDINGS.expired), reply.max_seconds * 1000);
    } catch (error) {
      this.finish(explain(error));
    }
  }

  /** Pass null to stop sending video. */
  async showCamera(track: MediaStreamTrack | null) {
    await this.videoSender?.replaceTrack(track);
    this.tell(
      track
        ? "The camera is now on. The member may hold up a letter."
        : "The camera is now off. Do not refer to earlier images as if you can still see them.",
    );
  }

  setMuted(muted: boolean) {
    for (const track of this.microphone?.getAudioTracks() ?? []) track.enabled = !muted;
  }

  /** Share something typed or uploaded so Nora can speak about it. */
  tell(content: string) {
    this.send({ type: "session.thinking.append", delegation_id: null, content: content.slice(0, 1500) });
  }

  stop(reason?: string) {
    this.send({ type: "session.close" });
    this.finish(reason);
  }

  async receive(event: any) {
    switch (event.type) {
      case "session.started":
        return this.handlers.onState("on");
      case "session.closed":
        return this.finish(ENDINGS[event.reason]);
      case "session.input_transcript.delta":
        return this.handlers.onSpeech("user", event.delta);
      case "session.output_transcript.delta":
        return this.handlers.onSpeech("nora", event.delta);
      case "error":
        console.warn("live_error", event.error?.code ?? event.code);
        return;
      case "response.event":
        if (event.event?.type === "response.output_item.done") await this.maybeRunTool(event.event.item);
        else if (["response.completed", "response.failed"].includes(event.event?.type)) {
          this.busy = false;
          this.resume();
        }
    }
  }

  private async maybeRunTool(item: { type: string; call_id: string; name: string; arguments: string }) {
    if (item?.type !== "function_call" || this.done.has(item.call_id)) return;
    this.done.add(item.call_id);
    this.pending++;
    this.busy = true;
    const output = await this.handlers.onTool(item.name, item.arguments);
    this.pending--;
    this.send({
      type: "response.item.create",
      item: { type: "function_call_output", call_id: item.call_id, output: JSON.stringify(output) },
    });
    this.owed = true;
    this.resume();
    // Carry on even if the "completed" event never arrives.
    setTimeout(() => {
      this.busy = false;
      this.resume();
    }, 2000);
  }

  /** The backend continues only when its turn has ended and every call has a result. */
  private resume() {
    if (!this.owed || this.busy || this.pending > 0) return;
    this.owed = false;
    this.send({ type: "response.create" });
  }

  private send(event: object) {
    if (this.channel?.readyState === "open") {
      this.channel.send(JSON.stringify({ event_id: crypto.randomUUID(), ...event }));
    }
  }

  private finish(reason?: string) {
    if (this.ended) return;
    this.ended = true;
    this.release();
    this.handlers.onState("off", reason);
  }

  private release() {
    clearTimeout(this.timer);
    this.microphone?.getTracks().forEach((t) => t.stop());
    // Give session.close a moment to leave before the connection goes away.
    setTimeout(() => this.peer?.close(), 300);
  }
}

function gathered(peer: RTCPeerConnection): Promise<void> {
  if (peer.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    const limit = setTimeout(resolve, 5000);
    peer.addEventListener("icegatheringstatechange", () => {
      if (peer.iceGatheringState === "complete") {
        clearTimeout(limit);
        resolve();
      }
    });
  });
}

export function explain(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError") return "Your browser blocked access. Allow it in the address bar, then try again.";
  if (name === "NotFoundError") return "No microphone or camera was found on this device.";
  if (name === "NotReadableError") return "Another app is using your microphone or camera. Close it, then try again.";
  return "That didn't start. Please try again.";
}
