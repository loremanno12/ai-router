/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: ["class"],
  content: ["./src/**/*.{js,jsx}"],
  prefix: "",
  theme: {
    container: {
      center: true,
      padding: "2rem",
      screens: {
        "2xl": "1400px",
      },
    },
    extend: {
      colors: {
        app: "#0A0A0F",
        surface: {
          DEFAULT: "#15151D",
          hover: "#1C1C26",
        },
        border: "#23232E",
        "primary-text": "#EDEDEF",
        "secondary-text": "#9CA3AF",
        "muted-text": "#6B7280",
        primary: {
          DEFAULT: "#7C5CFF",
          hover: "#6B4FE0",
          foreground: "#FFFFFF",
        },
        secondary: {
          DEFAULT: "#15151D",
          foreground: "#EDEDEF",
        },
        muted: {
          DEFAULT: "#1C1C26",
          foreground: "#9CA3AF",
        },
        accent: {
          DEFAULT: "#7C5CFF",
          foreground: "#FFFFFF",
        },
        destructive: {
          DEFAULT: "#EF4444",
          foreground: "#FFFFFF",
        },
        status: {
          online: "#22C55E",
          offline: "#EF4444",
        },
        background: "#0A0A0F",
        foreground: "#EDEDEF",
        card: {
          DEFAULT: "#15151D",
          foreground: "#EDEDEF",
        },
        popover: {
          DEFAULT: "#15151D",
          foreground: "#EDEDEF",
        },
        input: "#15151D",
        ring: "#7C5CFF",
      },
      borderRadius: {
        DEFAULT: "12px",
        lg: "12px",
        md: "12px",
        sm: "12px",
        pill: "999px",
      },
      fontFamily: {
        sans: ['"Inter"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"Geist Mono"', "ui-monospace", "monospace"],
      },
      fontSize: {
        badge: ["12px", { lineHeight: "16px" }],
      },
      boxShadow: {
        "focus-glow":
          "0 0 0 2px #7C5CFF, 0 0 20px rgba(124, 92, 255, 0.15)",
        "glow-subtle": "0 0 20px rgba(124, 92, 255, 0.15)",
      },
      transitionDuration: {
        ui: "150ms",
      },
      transitionTimingFunction: {
        ui: "ease",
      },
      keyframes: {
        "drawer-in": {
          from: { transform: "translateX(100%)" },
          to: { transform: "translateX(0)" },
        },
        "drawer-out": {
          from: { transform: "translateX(0)" },
          to: { transform: "translateX(100%)" },
        },
        "fade-in": {
          from: { opacity: "0" },
          to: { opacity: "1" },
        },
        "accordion-down": {
          from: { height: "0", opacity: "0" },
          to: { height: "var(--accordion-height)", opacity: "1" },
        },
        "accordion-up": {
          from: { height: "var(--accordion-height)", opacity: "1" },
          to: { height: "0", opacity: "0" },
        },
      },
      animation: {
        "drawer-in": "drawer-in 150ms ease",
        "drawer-out": "drawer-out 150ms ease",
        "fade-in": "fade-in 150ms ease",
        "accordion-down": "accordion-down 150ms ease",
        "accordion-up": "accordion-up 150ms ease",
      },
      minHeight: {
        prompt: "180px",
      },
    },
  },
  plugins: [require("tailwindcss-animate")],
};
