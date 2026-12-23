import { defineConfig } from "astro/config";

// SITE_BASE is set only when publishing to a GitHub Pages address that has a folder in it.
export default defineConfig({ base: process.env.SITE_BASE || "/", trailingSlash: "always" });
