/** Design tokens: Apple-neutral canvas + muted QSR semantic tints (WCAG AA). */
module.exports = {
  content: ['./templates/**/*.html', './static/js/**/*.js'],
  theme: {
    extend: {
      colors: {
        canvas: '#F5F5F7', ink: '#1D1D1F', 'ink-2': '#6E6E73', accent: '#0066CC',
        obsidian: '#1D1D1F', 'obsidian-hover': '#333336', hair: 'rgba(0,0,0,0.07)',
        ok: { DEFAULT: '#15803D', tint: '#DCFCE7' },
        warn: { DEFAULT: '#B45309', tint: '#FEF3C7' },
        info: { DEFAULT: '#1D4ED8', tint: '#DBEAFE' },
        bad: { DEFAULT: '#B91C1C', tint: '#FEE2E2' },
      },
      fontFamily: { sans: ['-apple-system', 'BlinkMacSystemFont', '"SF Pro Text"', 'Inter', 'system-ui', 'sans-serif'] },
      boxShadow: { tile: '0 1px 2px rgba(0,0,0,0.03)' },
      transitionTimingFunction: { spring: 'cubic-bezier(0.22, 1, 0.36, 1)' },
    },
  },
  plugins: [],
};
