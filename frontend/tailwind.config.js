/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: { 950: "#050507", 900: "#09090c", 850: "#0d0d11", 800: "#121217", 750: "#17171d", 700: "#1d1d25", 600: "#272731", 500: "#363642" },
        blood: { 50: "#fff1f2", 100: "#ffe0e2", 200: "#ffc5c9", 300: "#ff9aa2", 400: "#ff5d6b", 500: "#f8283c", 600: "#e0122a", 700: "#bc0a21", 800: "#9b0c20", 900: "#810f21", 950: "#47020c" },
      },
      fontFamily: {
        sans: ['"Inter Variable"', "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
        display: ['"Space Grotesk Variable"', '"Inter Variable"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      boxShadow: {
        glow: "0 0 0 1px rgba(248,40,60,.35), 0 8px 40px -8px rgba(248,40,60,.45)",
        card: "0 1px 0 0 rgba(255,255,255,.04) inset, 0 10px 30px -12px rgba(0,0,0,.8)",
      },
      keyframes: {
        "fade-up": { "0%": { opacity: 0, transform: "translateY(8px)" }, "100%": { opacity: 1, transform: "none" } },
        pulseRing: { "0%": { boxShadow: "0 0 0 0 rgba(248,40,60,.6)" }, "100%": { boxShadow: "0 0 0 10px rgba(248,40,60,0)" } },
        shimmer: { "0%": { backgroundPosition: "-400px 0" }, "100%": { backgroundPosition: "400px 0" } },
        "slide-in": { "0%": { opacity: 0, transform: "translateX(16px)" }, "100%": { opacity: 1, transform: "none" } },
      },
      animation: {
        "fade-up": "fade-up .35s ease-out both",
        "pulse-ring": "pulseRing 1.6s ease-out infinite",
        shimmer: "shimmer 1.4s linear infinite",
        "slide-in": "slide-in .25s ease-out both",
      },
    },
  },
  plugins: [],
};
