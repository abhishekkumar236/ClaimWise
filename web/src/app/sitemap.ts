import type { MetadataRoute } from "next";
import { SITE } from "@/lib/site";

// Only pages a visitor without an account can open. /legal is left out: it is marked noindex.
export default function sitemap(): MetadataRoute.Sitemap {
  return [
    { url: SITE.url, changeFrequency: "monthly", priority: 1 },
    { url: `${SITE.url}/signup`, changeFrequency: "yearly", priority: 0.6 },
    { url: `${SITE.url}/login`, changeFrequency: "yearly", priority: 0.4 },
  ];
}
