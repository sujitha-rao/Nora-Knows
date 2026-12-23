/** A live voice and camera session with GPT-Live over WebRTC. */

import { ApiError, type CallReport, type Turn } from "./api";

/** Where the session is, from pressing Talk to hanging up. */
export type LiveState = "off" | "connecting" | "on";

/** What the app does when something happens in the session. */
export interface LiveHandlers {
  onState: (state: LiveState, reason?: string) => void;
  /** `start` and `end` are milliseconds from the start of the call. */
  onSpeech: (role: "user" | "nora", delta: string, start?: number, end?: number) => void;
  onTool: (name: string, args: string) => Promise<object>;
  onAudio: (stream: MediaStream) => void;
  /** The numbers behind a call that connected, once it has ended. */
  onReport?: (report: CallReport) => void;
  /** The call ended here before it could tell OpenAI, so the server must close it. */
  onAbandoned?: (id: string) => void;
}

/** Swaps our connection offer for OpenAI's answer, through Nora's server. */
type Connect = (sdp: string, history: Turn[]) => Promise<{ id: string; sdp: string; max_seconds: number }>;

/** Plain words for the reasons a session can end. */
const ENDINGS: Record<string, string> = {
  expired: "The conversation reached its time limit.",
  content: "OpenAI ended the conversation for safety reasons.",
  connection_lost: "The connection dropped. Press Talk to start again.",
};

/** What each ending is called in the report. Anything else counts as "closed". */
const ENDED_BY: Record<string, CallReport["ended_by"]> = {
  close_requested: "member",
  expired: "time_limit",
  content: "content",
  connection_lost: "connection_lost",
};

/** One conversation by voice, from pressing Talk to hanging up. A new one is made each time. */
export class LiveSession {
  private peer?: RTCPeerConnection;
  private channel?: RTCDataChannel;
  private microphone?: MediaStream;
  private videoSender?: RTCRtpSender;
  private done = new Set<string>(); // tool calls already handled, since events can repeat
  private pending = 0; // tool calls still running
  private owed = false; // results were sent and the backend still has to be resumed
  private busy = false; // the backend turn that asked for the tool has not finished
  private timer?: ReturnType<typeof setTimeout>;
  private ended = false;
  private id = ""; // OpenAI's name for the call, once it exists
  private startedAt = 0; // when Nora began listening, or 0 if she never did
  private cameraAt = 0; // when the camera was last turned on, or 0 while it is off
  private measured = {
    camera_seconds: 0, tool_calls: 0, input_tokens: 0, cached_tokens: 0,
    cache_write_tokens: 0, output_tokens: 0, reasoning_tokens: 0,
  };

  constructor(
    private connect: Connect,
    private handlers: LiveHandlers,
  ) {}

  /** Open the microphone and connect. Failures are reported through onState. */
  async start(history: Turn[]) {
    this.handlers.onState("connecting");
    try {
      this.microphone = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (this.ended) return this.release();
      const peer = (this.peer = new RTCPeerConnection());
      peer.ontrack = ({ streams, track }) => this.handlers.onAudio(streams[0] ?? new MediaStream([track]));
      peer.onconnectionstatechange = () => {
        if (peer.connectionState === "failed") this.finish(ENDINGS.connection_lost, "connection_lost");
      };
      for (const track of this.microphone.getAudioTracks()) peer.addTrack(track, this.microphone);
      // Reserve the video line now, so the camera can start later without reconnecting.
      this.videoSender = peer.addTransceiver("video", { direction: "sendonly" }).sender;
      this.channel = peer.createDataChannel("oai-events");
      this.channel.onmessage = ({ data }) => void this.receive(JSON.parse(data));
      this.channel.onclose = () => this.finish();

      // Make an offer, send it through our server, and apply the answer that comes back.
      await peer.setLocalDescription(await peer.createOffer());
      await gathered(peer);
      const reply = await this.connect(peer.localDescription!.sdp, history);
      this.id = reply.id;
      // The member pressed End while this was connecting. OpenAI doesn't know that yet.
      if (this.ended) return this.abandon();
      await peer.setRemoteDescription({ type: "answer", sdp: reply.sdp });
      this.timer = setTimeout(() => this.stop(ENDINGS.expired, "expired"), reply.max_seconds * 1000);
    } catch (error) {
      this.finish(explain(error));
    }
  }

  /** Pass null to stop sending video. */
  async showCamera(track: MediaStreamTrack | null) {
    await this.videoSender?.replaceTrack(track);
    this.countCamera(!!track);
    this.tell(
      track
        ? "The camera is now on. The member may hold up a letter."
        : "The camera is now off. Do not refer to earlier images as if you can still see them.",
    );
  }

  /** Muting stops the sound here but keeps the session open. */
  setMuted(muted: boolean) {
    for (const track of this.microphone?.getAudioTracks() ?? []) track.enabled = !muted;
  }

  /** Share something typed or uploaded so Nora can speak about it. */
  tell(content: string) {
    this.send({ type: "session.thinking.append", delegation_id: null, content: content.slice(0, 1500) });
  }

  /** Hang up. */
  stop(reason?: string, how = "close_requested") {
    if (this.channel?.readyState === "open") this.send({ type: "session.close" });
    else this.abandon();
    this.finish(reason, how);
  }

  /** Have the server close a call that can't be told from here. */
  private abandon() {
    if (this.id) this.handlers.onAbandoned?.(this.id);
    this.id = ""; // only once
  }

  /** Handle one event from OpenAI. */
  async receive(event: any) {
    switch (event.type) {
      case "session.started":
        this.startedAt ||= Date.now();
        return this.handlers.onState("on");
      case "session.closed":
        return this.finish(ENDINGS[event.reason], event.reason);
      case "session.input_transcript.delta":
        return this.handlers.onSpeech("user", event.delta, event.start_ms, event.end_ms);
      case "session.output_transcript.delta":
        return this.handlers.onSpeech("nora", event.delta, event.start_ms, event.end_ms);
      case "error":
        console.warn("live_error", event.error?.code ?? event.code);
        return;
      case "response.event":
        if (event.event?.type === "response.output_item.done") await this.maybeRunTool(event.event.item);
        else if (["response.completed", "response.failed"].includes(event.event?.type)) {
          this.countTokens(event.event.response?.usage);
          this.busy = false;
          this.resume();
        }
    }
  }

  /** Run a tool the model asked for and send back its result. */
  private async maybeRunTool(item: { type: string; call_id: string; name: string; arguments: string }) {
    if (item?.type !== "function_call" || this.done.has(item.call_id)) return;
    this.done.add(item.call_id);
    this.pending++;
    this.measured.tool_calls++;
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

  /** Send an event, if the connection is still open. */
  private send(event: object) {
    if (this.channel?.readyState === "open") {
      this.channel.send(JSON.stringify({ event_id: crypto.randomUUID(), ...event }));
    }
  }

  /** Add up how long the camera has been on. */
  private countCamera(on: boolean) {
    if (this.cameraAt) this.measured.camera_seconds += (Date.now() - this.cameraAt) / 1000;
    this.cameraAt = on ? Date.now() : 0;
  }

  /** Add the tokens of one turn by the helper model that chooses tools. */
  private countTokens(usage: any) {
    if (!usage) return;
    this.measured.input_tokens += usage.input_tokens ?? 0;
    this.measured.cached_tokens += usage.input_tokens_details?.cached_tokens ?? 0;
    this.measured.cache_write_tokens += usage.input_tokens_details?.cache_write_tokens ?? 0;
    this.measured.output_tokens += usage.output_tokens ?? 0;
    this.measured.reasoning_tokens += usage.output_tokens_details?.reasoning_tokens ?? 0;
  }

  /** End once only, however many ways the ending is reported. */
  private finish(reason?: string, how = "") {
    if (this.ended) return;
    this.ended = true;
    this.countCamera(false);
    if (this.startedAt) {
      const seconds = (Date.now() - this.startedAt) / 1000;
      this.handlers.onReport?.({ ...this.measured, seconds, ended_by: ENDED_BY[how] ?? "closed" });
    }
    this.release();
    this.handlers.onState("off", reason);
  }

  /** Let go of the microphone and the connection. */
  private release() {
    clearTimeout(this.timer);
    this.microphone?.getTracks().forEach((t) => t.stop());
    // Give session.close a moment to leave before the connection goes away.
    setTimeout(() => this.peer?.close(), 300);
  }
}

/** Wait until the offer lists every network route, or five seconds at most. */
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

/** Say why the microphone, camera or session did not start, and what to do. */
export function explain(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError") return "Your browser blocked access. Allow it in the address bar, then try again.";
  if (name === "NotFoundError") return "No microphone or camera was found on this device.";
  if (name === "NotReadableError") return "Another app is using your microphone or camera. Close it, then try again.";
  return "That didn't start. Please try again.";
}
