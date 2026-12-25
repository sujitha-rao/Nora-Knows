/** The moving picture beside the sign-in form: a question, the page that answers it, and the proof marked. */

import { NoraMark } from "./Icon";

/** Only decoration, so screen readers skip it. With motion turned off it is a still picture. */
export const Scene = () => (
  <div className="scene" aria-hidden="true">
    <p className="scene-asked">How do I get a ride to my doctor?</p>
    <div className="scene-page">
      <i style={{ width: "46%" }} className="scene-title" />
      <i style={{ width: "94%" }} />
      <i style={{ width: "88%" }} />
      <i style={{ width: "91%" }} className="scene-marked" />
      <i style={{ width: "62%" }} className="scene-marked" />
      <i style={{ width: "90%" }} />
      <i style={{ width: "84%" }} />
      <i style={{ width: "70%" }} />
      <b>1</b>
      <small>34</small>
    </div>
    <p className="scene-answer">
      <NoraMark />
      <span>
        Rides are free. Call two business days ahead. <b>1</b>
      </span>
    </p>
  </div>
);
