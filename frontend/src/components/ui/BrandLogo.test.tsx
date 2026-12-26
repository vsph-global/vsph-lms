// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import BrandLogo, { APP_NAME } from './BrandLogo'

describe('BrandLogo', () => {
  it('uses the transparent SVG wordmark and VSPH product name', () => {
    render(<BrandLogo size="lg" />)
    const image = screen.getByRole('img', { name: 'VSPH' })
    expect(image).toHaveAttribute('src', '/branding/vsph-logo.svg')
    expect(image).toHaveClass('h-14')
    expect(image.parentElement?.className).not.toMatch(/\bbg-/)
    expect(APP_NAME).toBe('VSPH LMS')
  })

  it.each([false, true])('prevents native image dragging and selection (iconOnly=%s)', (iconOnly) => {
    render(
      <div>
        <BrandLogo iconOnly={iconOnly} />
        <span data-testid="selectable-neighbor">Selectable text</span>
      </div>,
    )
    const image = screen.getByRole('img', { name: 'VSPH' })
    expect(image).toHaveAttribute('draggable', 'false')
    expect(image).toHaveClass('select-none', '[-webkit-user-drag:none]')
    expect(image.parentElement).toHaveClass('select-none')
    expect(screen.getByTestId('selectable-neighbor')).not.toHaveClass('select-none')
  })

  it('uses the matching SVG mark without a dark badge in the collapsed sidebar', () => {
    render(<BrandLogo iconOnly />)
    const image = screen.getByRole('img', { name: 'VSPH' })
    expect(image).toHaveAttribute('src', '/branding/vsph-mark.svg')
    expect(image).toHaveClass('h-7', 'w-7')
    expect(image.parentElement?.className).not.toMatch(/\bbg-/)
  })
})
