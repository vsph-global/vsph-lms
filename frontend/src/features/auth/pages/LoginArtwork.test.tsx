// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { render } from '@testing-library/react'
import LoginArtwork from './LoginArtwork'

describe('LoginArtwork', () => {
  it('renders the static LMS asset with reserved dimensions and no canvas', () => {
    const { container } = render(<LoginArtwork />)
    const image = container.querySelector('img')
    expect(image).toHaveAttribute('src', `${import.meta.env.BASE_URL}branding/lms-login-artwork.webp`)
    expect(image).toHaveAttribute('width', '800')
    expect(image).toHaveAttribute('height', '380')
    expect(image).toHaveAttribute('decoding', 'async')
    expect(image).toHaveAttribute('draggable', 'false')
    expect(container.querySelector('canvas')).toBeNull()
  })

  it('keeps the decorative artwork out of the accessibility tree', () => {
    const { container, queryByRole } = render(<LoginArtwork />)
    expect(container.firstElementChild).toHaveAttribute('aria-hidden', 'true')
    expect(container.querySelector('img')).toHaveAttribute('alt', '')
    expect(queryByRole('img')).toBeNull()
  })
})
