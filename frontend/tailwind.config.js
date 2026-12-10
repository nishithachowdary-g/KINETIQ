/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        obsidian: "#06070B",
        charcoal: {
          950: "#0A0C12",
          900: "#0D1017",
          800: "#141824",
          700: "#1D2333",
        },
        violet: {
          electric: "#8B5CF6",
          glow: "#A78BFA",
        },
        cyan: {
          electric: "#06B6D4",
          glow: "#22D3EE",
        },
      },
      fontFamily: {
        display: ['"Space Grotesk"', "sans-serif"],
        sans: ['"Inter"', "sans-serif"],
        mono: ['"JetBrains Mono"', "monospace"],
      },
      boxShadow: {
        glass: "0 8px 32px rgba(0, 0, 0, 0.55)",
        "glow-violet": "0 0 24px rgba(139, 92, 246, 0.25)",
        "glow-cyan": "0 0 24px rgba(6, 182, 212, 0.25)",
      },
    },
  },
  plugins: [],
};
