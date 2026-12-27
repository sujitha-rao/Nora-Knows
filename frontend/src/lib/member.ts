/** Who is signed in, for the parts of the page that greet them or save things for them. */

import { createContext } from "react";

export interface Member {
  /** Random, and different for each person. */
  id: string;
  /** The signed-in name. */
  name: string;
  /** The demo account, which anyone may use. Nothing is saved for it. */
  shared: boolean;
  /** May ask about a PDF of their own. */
  uploads: boolean;
  /** Uploading is switched on here, for some accounts at least. */
  offered: boolean;
}

export const MemberContext = createContext<Member>({ id: "", name: "", shared: true, uploads: false, offered: false });
