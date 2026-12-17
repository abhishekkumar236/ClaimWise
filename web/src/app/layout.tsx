import type { Metadata, Viewport } from "next";
import { fontVariables } from "@/app/fonts";
import { Providers } from "@/app/providers";
import { BAR_COLOURS, THEME_SCRIPT } from "@/lib/theme";
import { SITE } from "@/lib/site";
import "@/styles/app.css";

// Every page's defaults. A page sets its own `title` and the template adds " | ClaimWise".
export const metadata: Metadata = {
  metadataBase: new URL(SITE.url),
  title: { default: SITE.title, template: "%s | ClaimWise" },
  description: SITE.description,
  applicationName: "ClaimWise",
  openGraph: { type: "website", siteName: "ClaimWise", locale: "en_IN", title: SITE.title, description: SITE.pitch },
  twitter: { card: "summary_large_image", title: SITE.title, description: SITE.pitch },
};

// The paper colour of each scheme, for the phone's browser bar. The theme switch repaints these for a forced choice.
export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: BAR_COLOURS.light },
    { media: "(prefers-color-scheme: dark)", color: BAR_COLOURS.dark },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  // THEME_SCRIPT sets data-theme on <html> before React starts (D53), so React must not complain that the attribute
  // isn't in what the server sent. suppressHydrationWarning covers <html>'s own attributes only, nothing inside.
  return (
    <html lang="en" className={fontVariables} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-primary focus:px-4 focus:py-2 focus:text-on-primary"
        >
          Skip to content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
