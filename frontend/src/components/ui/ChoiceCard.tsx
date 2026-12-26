// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { ChevronRight } from 'lucide-react'

export interface ChoiceCardProps {
  icon: React.ReactNode
  title: string
  description?: string
  /** Highlights the card as the recommended / current choice. */
  selected?: boolean
  /** Text colour applied to icon + title when selected. */
  color?: string
  /** Background applied to the icon chip (and card when selected). */
  bg?: string
  /** Border colour applied when selected. */
  border?: string
  onClick: () => void
}

/**
 * A single selectable option rendered as a card with an icon, title and
 * description. Used by the login "Continue as" flow for both role and
 * organization selection, and available for any other pick-one-of-many UI.
 */
export default function ChoiceCard({
  icon,
  title,
  description,
  selected = false,
  color = 'text-vsph-core-blue',
  bg = 'bg-vsph-core-blue/5',
  border = 'border-vsph-core-blue/30',
  onClick,
}: ChoiceCardProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`w-full group flex items-center gap-4 px-4 py-3.5 rounded-md border transition-[background-color,border-color,box-shadow,transform,scale] duration-150 hover:border-vsph-navy/25 hover:bg-vsph-grey/60 motion-safe:active:scale-[0.98] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-vsph-core-blue ${
        selected ? `${border} ${bg} shadow-sm` : 'border-vsph-navy/10 bg-white'
      }`}
    >
      <div aria-hidden="true" className={`shrink-0 h-10 w-10 rounded-md flex items-center justify-center overflow-hidden ${bg} ${color} ${selected ? '' : 'motion-safe:group-hover:scale-105 transition-transform'}`}>
        {icon}
      </div>
      <div className="min-w-0 flex-1 text-left">
        <p className={`font-semibold text-[14px] [overflow-wrap:anywhere] ${selected ? color : 'text-vsph-navy'}`}>{title}</p>
        {description && <p className="text-xs text-vsph-navy/70 mt-0.5 leading-snug [overflow-wrap:anywhere]">{description}</p>}
      </div>
      <ChevronRight aria-hidden="true" className={`h-4 w-4 shrink-0 transition-transform motion-safe:group-hover:translate-x-0.5 ${selected ? color : 'text-vsph-navy/40'}`} />
    </button>
  )
}
