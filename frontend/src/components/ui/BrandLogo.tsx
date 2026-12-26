// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

// Existing VSPH vector artwork from the Leads project (unmodified).
const logo = '/branding/vsph-logo.svg'
const mark = '/branding/vsph-mark.svg'

export const APP_NAME = 'VSPH LMS'

const SIZES = {
  sm: { logo: 'h-7', box: 'px-2.5 py-1.5' },
  md: { logo: 'h-10', box: 'px-3 py-1.5' },
  lg: { logo: 'h-14', box: 'px-4 py-2.5' },
} as const

interface BrandLogoProps {
  size?: keyof typeof SIZES
  /** Hide the wordmark and show the icon alone, e.g. in the collapsed sidebar. */
  iconOnly?: boolean
  className?: string
}

/** Platform logo: transparent, navy-lettered VSPH artwork on existing light surfaces. */
export default function BrandLogo({ size = 'md', iconOnly = false, className = '' }: Readonly<BrandLogoProps>) {
  if (iconOnly) {
    return (
      <span className={`inline-flex items-center justify-center select-none p-1.5 ${className}`}>
        <img src={mark} alt="VSPH" draggable={false} className="h-7 w-7 object-contain select-none [-webkit-user-drag:none]" />
      </span>
    )
  }

  const s = SIZES[size]
  return (
    <span className={`inline-flex items-center justify-center select-none ${s.box} ${className}`}>
      <img src={logo} alt="VSPH" draggable={false} className={`${s.logo} w-auto object-contain select-none [-webkit-user-drag:none]`} />
    </span>
  )
}
