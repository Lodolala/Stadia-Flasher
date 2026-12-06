/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: {
          950: '#07070a',
          900: '#0b0b0f',
          850: '#101014',
          800: '#15151b',
          700: '#1d1d25',
          600: '#272731',
          500: '#34343f',
        },
        mist: {
          100: '#f4f4f7',
          200: '#dcdce3',
          300: '#b6b6c2',
          400: '#91919f',
          500: '#6e6e7c',
          600: '#4e4e5a',
        },
        stadia: {
          blue: '#ffffff',
          red: '#EA4335',
          yellow: '#FBBC04',
          green: '#34A853',
        },
        ok: '#3ddc84',
        warn: '#f5a524',
        danger: '#f4536b',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'Segoe UI', 'Microsoft YaHei', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'Consolas', 'monospace'],
      },
      boxShadow: {
        glow: '0 0 40px -8px rgba(255,255,255,.35)',
        'glow-sm': '0 0 20px -6px rgba(255,255,255,.3)',
        card: '0 24px 60px -24px rgba(0,0,0,.9)',
      },
      keyframes: {
        drift: {
          '0%,100%': { transform: 'translate3d(0,0,0) scale(1)' },
          '33%': { transform: 'translate3d(4%,-3%,0) scale(1.08)' },
          '66%': { transform: 'translate3d(-3%,4%,0) scale(.96)' },
        },
        shimmer: {
          '0%': { backgroundPosition: '200% 50%' },
          '100%': { backgroundPosition: '-200% 50%' },
        },
        breathe: {
          '0%,100%': { opacity: '.45' },
          '50%': { opacity: '.9' },
        },
        sweep: {
          '0%': { transform: 'translateX(-100%)' },
          '100%': { transform: 'translateX(200%)' },
        },
      },
      animation: {
        drift: 'drift 26s ease-in-out infinite',
        shimmer: 'shimmer 8s linear infinite',
        breathe: 'breathe 4s ease-in-out infinite',
        sweep: 'sweep 2.2s ease-in-out infinite',
      },
    },
  },
  plugins: [],
}
