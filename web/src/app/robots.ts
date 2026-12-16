import type { MetadataRoute } from "next";
import { SITE } from "@/lib/site";

// Public pages may be crawled; the app pages need a login and the API isn't for search engines.
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: ["/", "/legal", "/login", "/signup"],
      disallow: ["/ask", "/documents", "/account", "/users", "/api/"],
    },
    sitemap: `${SITE.url}/sitemap.xml`,
  };
}
