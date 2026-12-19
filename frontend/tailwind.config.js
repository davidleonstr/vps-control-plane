const token = (name) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        canvas: token("canvas"), surface: token("surface"), raised: token("raised"),
        line: token("line"), ink: token("ink"), muted: token("muted"), accent: token("accent"),
      },
      fontFamily: {
        sans: ['"Inter Variable"', "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono Variable"', "ui-monospace", "monospace"],
      },
      boxShadow: { card: "0 1px 2px rgb(0 0 0 / 0.12)" },
    },
  },
  plugins: [],
};
