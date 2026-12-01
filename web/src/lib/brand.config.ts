/**
 * This app's brand settings — the only theme values that differ between apps
 * built on jimbo-ui. Owned by the app: jimbo-ui updates never overwrite it.
 */

import type { Theme } from "./theme";

export const BRAND = {
  /** The app's name — the header text in the top bar; a dot in it takes the accent ("jimbo.ui"). */
  name: "traqfreq",
  /** The look before an admin changes anything: accent and background, plus highlight and support or leave them inferred.
   *  Keep src/styles/tokens.css in step (jimbo-ui: scripts/tokens.mjs). */
  defaultTheme: { accent: "#F0D722", highlight: "#FF3341", background: "#111111", support: "#4DA3DD", motif: "squares", backdrop: { pattern: "none", base: "solid" } } satisfies Theme,
  // ↑ the Berlin look (dark), jimbo-ui#11; its Fira Sans type comes with that release (FONTS has no fira-sans in 0.18.1).
  /** localStorage key prefix; index.html's pre-paint script reads `<prefix>.themeVars`. */
  storagePrefix: "traqfreq",
  /** Section colours (C9, jimbo-ui#11, pending): the lines L1 H2 T3 D4 M5 F6 S0 in that order (S, SETUP, is ink: the text colour, so no entry).
   *  Kept in step with src/styles/tokens.css (jimbo-ui's scripts/tokens.mjs --sections=…). */
  sections: ["#E60012", "#0079C2", "#00843A", "#7354C2", "#B0006E", "#6D4C2F"],
};
