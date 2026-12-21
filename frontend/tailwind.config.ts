import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/features/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}"
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-dm-sans)", "DM Sans", "sans-serif"],
        display: ["var(--font-sora)", "Sora", "sans-serif"],
        mono: ["var(--font-jetbrains)", "JetBrains Mono", "monospace"]
      },
      fontSize: {
        xs: ["12px", "18px"],
        sm: ["14px", "20px"],
        md: ["16px", "24px"],
        base: ["16px", "24px"],
        lg: ["18px", "26px"],
        xl: ["20px", "28px"],
        "2xl": ["36px", "44px"],
        "3xl": ["72px", "80px"]
      },
      spacing: {
        "token-8": "8px",
        "token-12": "12px",
        "token-16": "16px",
        "token-20": "20px",
        "token-24": "24px",
        "token-32": "32px",
        "token-64": "64px",
        "token-80": "80px"
      },
      colors: {
        border: "hsl(var(--border))",
        input: "hsl(var(--input))",
        ring: "hsl(var(--ring))",
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        primary: {
          DEFAULT: "hsl(var(--primary))",
          foreground: "hsl(var(--primary-foreground))"
        },
        secondary: {
          DEFAULT: "hsl(var(--secondary))",
          foreground: "hsl(var(--secondary-foreground))"
        },
        destructive: {
          DEFAULT: "hsl(var(--destructive))",
          foreground: "hsl(var(--destructive-foreground))"
        },
        muted: {
          DEFAULT: "hsl(var(--muted))",
          foreground: "hsl(var(--muted-foreground))"
        },
        accent: {
          DEFAULT: "hsl(var(--accent))",
          foreground: "hsl(var(--accent-foreground))"
        },
        card: {
          DEFAULT: "hsl(var(--card))",
          foreground: "hsl(var(--card-foreground))"
        },
        "text-primary": "hsl(var(--text-primary))",
        "text-secondary": "hsl(var(--text-secondary))",
        "text-tertiary": "hsl(var(--text-tertiary))",
        brand: {
          DEFAULT: "hsl(var(--brand))",
          strong: "hsl(var(--brand-strong))",
          foreground: "hsl(var(--brand-foreground))"
        },
        "border-default": "hsl(var(--border-default))",
        "border-muted": "hsl(var(--border-muted))",
        "border-accent": "hsl(var(--border-accent))",
        teal: {
          50: "#f0fdfa",
          100: "#ccfbf1",
          200: "#99f6e4",
          300: "#5eead4",
          400: "#2dd4bf",
          500: "#14b8a6",
          600: "#0d9488",
          700: "#0f766e",
          800: "#115e59",
          900: "#134e4a"
        },
        emerald: {
          50: "#ecfdf5",
          100: "#d1fae5",
          500: "#10b981",
          600: "#059669",
          700: "#047857"
        },
        surface: {
          page: "hsl(var(--surface-page))",
          subtle: "hsl(var(--surface-subtle))",
          dark: "hsl(var(--surface-dark))"
        },
        status: {
          success: {
            bg: "hsl(var(--status-success-bg))",
            fg: "hsl(var(--status-success-fg))",
            border: "hsl(var(--status-success-border))"
          },
          warning: {
            bg: "hsl(var(--status-warning-bg))",
            fg: "hsl(var(--status-warning-fg))",
            border: "hsl(var(--status-warning-border))"
          },
          danger: {
            bg: "hsl(var(--status-danger-bg))",
            fg: "hsl(var(--status-danger-fg))",
            border: "hsl(var(--status-danger-border))"
          },
          info: {
            bg: "hsl(var(--status-info-bg))",
            fg: "hsl(var(--status-info-fg))",
            border: "hsl(var(--status-info-border))"
          }
        }
      },
      borderRadius: {
        sm: "8px",
        md: "12px",
        lg: "16px",
        xl: "16px",
        "2xl": "20px"
      },
      keyframes: {
        "fade-in": {
          "0%": { opacity: "0", transform: "translateY(10px)" },
          "100%": { opacity: "1", transform: "translateY(0)" }
        },
        "slide-in": {
          "0%": { transform: "translateX(-20px)", opacity: "0" },
          "100%": { transform: "translateX(0)", opacity: "1" }
        },
        pulse2: {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.5" }
        },
        "spin-slow": {
          from: { transform: "rotate(0deg)" },
          to: { transform: "rotate(360deg)" }
        }
      },
      animation: {
        "fade-in": "fade-in 0.5s ease forwards",
        "slide-in": "slide-in 0.4s ease forwards",
        "pulse-slow": "pulse2 3s ease-in-out infinite",
        "spin-slow": "spin-slow 8s linear infinite"
      },
      boxShadow: {
        subtle: "var(--shadow-subtle)",
        medium: "var(--shadow-medium)",
        large: "var(--shadow-large)",
        sm: "var(--shadow-subtle)",
        md: "var(--shadow-medium)",
        lg: "var(--shadow-large)"
      },
      transitionDuration: {
        instant: "150ms",
        fast: "200ms",
        page: "700ms"
      }
    }
  },
  plugins: []
};

export default config;
