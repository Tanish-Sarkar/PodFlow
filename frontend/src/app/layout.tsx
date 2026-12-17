import type { Metadata, Viewport } from "next";
import { SITE_DESCRIPTION, SITE_NAME, SITE_TITLE, isIndexable, siteUrl } from "@/lib/site";
import { WebVitalsLoader } from "@/components/web-vitals-loader";
import { ThemeProvider } from "@/components/theme-provider";
import "./globals.css";

// Web Vitals reporting is opt-in, so the client code is not shipped unless it is used.
const reportWebVitals =
  Boolean(process.env.NEXT_PUBLIC_VITALS_ENDPOINT) || process.env.NODE_ENV === "development";

export const metadata: Metadata = {
  ...(siteUrl ? { metadataBase: siteUrl } : {}),
  applicationName: SITE_NAME,
  title: {
    default: SITE_TITLE,
    template: `%s | ${SITE_NAME}`,
  },
  description: SITE_DESCRIPTION,
  robots: isIndexable ? { index: true, follow: true } : { index: false, follow: false },
};

export const viewport: Viewport = {
  themeColor: [{ media: "(prefers-color-scheme: light)", color: "#F8F7F3" }, { media: "(prefers-color-scheme: dark)", color: "#181818" }],
  colorScheme: "light dark",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full flex flex-col">
        <ThemeProvider>
          {reportWebVitals ? <WebVitalsLoader /> : null}
          {children}
        </ThemeProvider>
      </body>
    </html>
  );
}
