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
  defaultTheme: {
    accent: "#F0D722", highlight: "#FF3341", background: "#111111", support: "#4DA3DD",
    fonts: { headings: "fira-sans", body: "fira-sans", headingsWeight: 700, bodyWeight: 400, headingsTracking: -0.01, bodyTracking: 0 },
    motif: "squares", backdrop: { pattern: "none", base: "solid" },
  } satisfies Theme,
  // ↑ the Berlin look (dark), as jimbo-ui 0.18.2 ships it (Everyday → Berlin). Fira Sans stays self-hosted (index.html marker).
  /** localStorage key prefix; index.html's pre-paint script reads `<prefix>.themeVars`. */
  storagePrefix: "traqfreq",
  /** Section colours (C9, jimbo-ui 0.18.2): the lines L1 H2 T3 D4 M5 F6 in that order; S0 (SETUP) is ink, section 0 = the
   *  text colour, so no entry. Kept in step with src/styles/tokens.css:
   *  jimbo-ui's scripts/tokens.mjs '#F0D722' '#FF3341' '#111111' '#4DA3DD' --headings=fira-sans --body=fira-sans --sections=#E60012,#0079C2,#00843A,#7354C2,#B0006E,#6D4C2F */
  sections: ["#E60012", "#0079C2", "#00843A", "#7354C2", "#B0006E", "#6D4C2F"],
};
