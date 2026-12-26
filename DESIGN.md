# VSPH Design System

## Color Palette

| Token | Hex | Usage |
|---|---|---|
| `vsph-navy` | `#00255A` | Primary backgrounds, headings, primary buttons |
| `vsph-core-blue` | `#0069C8` | Primary actions, links, hover states, active nav |
| `vsph-light-blue` | `#50C0E8` | Accents, subtle highlights |
| `vsph-grey` | `#F1F2F2` | Page background, muted surfaces |
| `vsph-white` | `#FFFFFF` | Card backgrounds, inverse text |
| `vsph-black` | `#000000` | Body text |

## Semantic Colors

| Status | Hex | Class |
|---|---|---|
| New | `#0069C8` | `bg-vsph-core-blue text-white` |
| Read | `#00255A` | `bg-vsph-navy text-white` |
| Replied | `#7C3AED` | `bg-purple-600 text-white` |
| Archived | `#F1F2F2` | `bg-vsph-grey text-vsph-navy` |
| Pending | `#0069C8` | `bg-vsph-core-blue text-white` |
| Confirmed | `#00255A` | `bg-vsph-navy text-white` |
| Unsubscribed | `#F1F2F2` | `bg-vsph-grey text-vsph-navy` |
| Bounced | `#EF4444` | `bg-red-600 text-white` |
| Draft | `#F1F2F2` | `bg-vsph-grey text-vsph-navy` |
| Sending | `#0069C8` | `bg-vsph-core-blue text-white` |
| Sent | `#00255A` | `bg-vsph-navy text-white` |
| Failed | `#EF4444` | `bg-red-600 text-white` |

## Typography

- **Font**: Inter (sans-serif), Arial fallback
- **Headings**: `vsph-navy`, font-semibold or font-bold
- **Body**: `vsph-navy` / `vsph-navy/60` for secondary
- **Captions**: `text-xs text-vsph-navy/60`

## Spacing

- Page padding: `p-6` (24px)
- Section gap: `space-y-6`
- Card padding: `p-4` or `p-6`
- Grid gap: `gap-4` or `gap-6`

## Layout

- **Sidebar**: `w-64`, `bg-white`, `border-r border-vsph-grey`, hidden on mobile (`md:flex`)
- **Header**: `bg-white`, `border-b border-vsph-grey`, `px-6 py-4`, sticky feel
- **Main**: `flex-1 overflow-y-auto p-6`
- **Page background**: `bg-vsph-grey text-vsph-navy`
- **Page max-width**: None (full width admin)

## Components

### Button (Primary)
`rounded-md bg-vsph-navy px-4 py-2.5 text-sm font-semibold text-white hover:bg-vsph-core-blue disabled:opacity-60 focus:outline-none focus:ring-2 focus:ring-vsph-core-blue`

### Button (Secondary/Ghost)
`rounded-md border border-vsph-grey bg-white px-3 py-2 text-sm text-vsph-navy hover:bg-vsph-grey disabled:opacity-60 focus:outline-none focus:ring-2 focus:ring-vsph-core-blue`

### Button (Danger)
`rounded-md border border-vsph-grey bg-white px-3 py-2 text-xs text-red-600 hover:bg-red-50 disabled:opacity-60 focus:outline-none focus:ring-2 focus:ring-red-600`

### Input
`rounded-md border border-vsph-grey bg-white px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vsph-core-blue disabled:opacity-60`

### Select
Same as Input, plus `appearance-none`

### Card
`rounded-md border border-vsph-grey bg-white overflow-hidden` with inner `p-4` or `p-6`

### Badge (Status)
`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold` + semantic color

### Empty State
Centered text, `text-vsph-navy/60`, `py-6`, `text-center`

### Form Label
`text-sm font-medium text-vsph-navy/80 mb-1 block`

### Form Helper
`text-xs text-vsph-navy/60 mt-1`

## Z-Index

- Overlay/modal backdrop: `z-50`
- Modal content: `z-50` (sibling of backdrop)
- Toasts/notifications: `z-60` (not yet implemented)

## Rules

1. No arbitrary colors — use the theme tokens only.
2. No `!important`.
3. All buttons need hover and disabled states.
4. All inputs need focus rings.
5. Cards need subtle borders, never shadows heavier than `shadow-sm`.
6. Modals need a clickable backdrop that closes them.
7. Empty states guide the user to the next action.
8. Primary action buttons use `vsph-navy`, secondary use ghost style.
9. Destructive actions use red text on white, never filled red.
10. Table rows use `divide-y divide-vsph-grey`, never zebra striping.
