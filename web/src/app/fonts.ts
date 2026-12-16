import { IBM_Plex_Sans, IBM_Plex_Sans_Devanagari, IBM_Plex_Serif, Noto_Serif_Devanagari } from "next/font/google";

// next/font downloads the files at build time and serves them from this site: no request to Google from the
// browser, and no layout jump while fonts load. Each font sets a CSS variable that theme.css reads (--font-sans,
// --font-serif). The classes go on <html> so the variables exist where @theme defines --font-sans (:root).

export const plexSans = IBM_Plex_Sans({
  subsets: ["latin"],
  style: ["normal", "italic"],
  variable: "--font-plex-sans", // a variable font: one file for every weight
});

export const plexSerif = IBM_Plex_Serif({
  subsets: ["latin"],
  weight: ["400", "500"],
  style: ["normal", "italic"],
  variable: "--font-plex-serif",
});

// Devanagari: not preloaded. The browser fetches it only when Hindi text is on the page (unicode-range).
export const plexSansDevanagari = IBM_Plex_Sans_Devanagari({
  subsets: ["devanagari"],
  weight: ["400", "500", "600"],
  variable: "--font-plex-sans-devanagari",
  preload: false,
});

export const notoSerifDevanagari = Noto_Serif_Devanagari({
  subsets: ["devanagari"],
  weight: ["400", "500"],
  variable: "--font-noto-serif-devanagari",
  preload: false,
});

export const fontVariables = [plexSans, plexSerif, plexSansDevanagari, notoSerifDevanagari]
  .map((font) => font.variable)
  .join(" ");
