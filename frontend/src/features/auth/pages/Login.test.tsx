// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { beforeEach, describe, it, expect, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { useTenant, type TenantContextValue } from '@/context/TenantContext'

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return { ...actual, useNavigate: () => vi.fn() }
})

vi.mock('@/context/TenantContext', () => ({ useTenant: vi.fn() }))

vi.mock('@/lib/auth', () => ({
  setStoredUser: vi.fn(),
  setStoredToken: vi.fn(),
  setStoredRefreshToken: vi.fn(),
  setStoredOrganizations: vi.fn(),
  getStoredUser: vi.fn().mockReturnValue(null),
}))

vi.mock('@/lib/toastApi', () => ({ showToast: vi.fn() }))
vi.mock('@/lib/auditLog', () => ({ appendLoginAudit: vi.fn() }))
vi.mock('@/lib/api/auth', () => ({ loginApi: vi.fn().mockResolvedValue({}) }))
vi.mock('@/lib/constants', () => ({
  ROLE_PATHS: { super_admin: '/super-admin', institute_admin: '/institute-admin', instructor: '/instructor', student: '/student' },
}))

import Login from './Login'

const defaultTenant: TenantContextValue = {
  tenant: null,
  slug: null,
  loading: false,
  refreshTenant: async () => {},
}

beforeEach(() => {
  vi.mocked(useTenant).mockReturnValue(defaultTenant)
})

describe('Login', () => {
  it('renders the sign-in heading and accessible, empty credential fields', () => {
    render(<MemoryRouter><Login /></MemoryRouter>)
    const productLabel = screen.getByText('VSPH LMS')
    expect(productLabel).toBeVisible()
    expect(productLabel.closest('[aria-hidden="true"]')).toBeNull()
    expect(screen.getByRole('heading', { level: 1, name: 'Sign in to LMS' })).toBeVisible()
    expect(screen.getByText('Sign in to your learning workspace.')).toBeVisible()
    expect(screen.getByRole('main')).toBeInTheDocument()
    expect(screen.getByRole('form', { name: 'Sign in to LMS' })).toHaveAttribute('novalidate')

    const email = screen.getByLabelText(/^email$/i)
    expect(email).toHaveAttribute('type', 'email')
    expect(email).toHaveAttribute('placeholder', 'name@example.com')
    expect(email).toHaveAttribute('autocomplete', 'username')
    expect(email).toHaveAttribute('name', 'email')
    expect(email).toHaveAttribute('spellcheck', 'false')
    expect(email).toHaveAttribute('autocapitalize', 'none')
    expect(email).toBeRequired()
    expect(email).toHaveValue('')

    const password = screen.getByLabelText(/^password$/i)
    expect(password).toHaveAttribute('type', 'password')
    expect(password).toHaveAttribute('autocomplete', 'current-password')
    expect(password).toHaveAttribute('name', 'password')
    expect(password).toBeRequired()
    expect(password).not.toHaveAttribute('placeholder')
    expect(password).toHaveValue('')

    expect(screen.getByRole('button', { name: /^sign in$/i })).toBeEnabled()
    expect(screen.getByRole('link', { name: /forgot password/i })).toHaveAttribute('href', '/forgot-password')
  })

  it.each([null, '/branding/tenant-logo.svg'])('uses the tenant name instead of the platform label (logo=%s)', (logoUrl) => {
    vi.mocked(useTenant).mockReturnValue({
      ...defaultTenant,
      tenant: {
        name: 'Example Academy',
        logo_url: logoUrl,
        primary_color: null,
        accent_color: null,
      },
    })
    const { container } = render(<MemoryRouter><Login /></MemoryRouter>)
    const tenantLabel = screen.getByText('Example Academy')
    expect(tenantLabel).toBeVisible()
    expect(tenantLabel.closest('[aria-hidden="true"]')).toBeNull()
    expect(screen.queryByText('VSPH LMS')).not.toBeInTheDocument()
    if (logoUrl) {
      const logo = container.querySelector(`img[src="${logoUrl}"]`)
      expect(logo).toBeInTheDocument()
      expect(logo).toHaveAttribute('draggable', 'false')
      expect(logo).toHaveClass('select-none', '[-webkit-user-drag:none]')
      if (!logo) throw new Error('Expected custom tenant logo')
      expect(fireEvent.dragStart(logo)).toBe(false)
    } else {
      expect(screen.getByRole('img', { name: 'VSPH' })).toBeVisible()
    }
  })

  it.each(['', '   '])('uses the platform label when the tenant name is blank (%j)', (name) => {
    vi.mocked(useTenant).mockReturnValue({
      ...defaultTenant,
      tenant: {
        name,
        logo_url: null,
        primary_color: null,
        accent_color: null,
      },
    })
    render(<MemoryRouter><Login /></MemoryRouter>)
    const productLabel = screen.getByText('VSPH LMS')
    expect(productLabel).toBeVisible()
    expect(productLabel.closest('[aria-hidden="true"]')).toBeNull()
  })

  it('falls back after a failed tenant logo and uses a new URL when branding changes', () => {
    const broken = '/branding/missing-tenant-logo.svg'
    const replacement = '/branding/new-tenant-logo.svg'
    const tenant = {
      name: 'Example Academy',
      logo_url: broken,
      primary_color: null,
      accent_color: null,
    }
    vi.mocked(useTenant).mockReturnValue({ ...defaultTenant, tenant })
    const { container, rerender } = render(<MemoryRouter><Login /></MemoryRouter>)
    const brokenLogo = container.querySelector(`img[src="${broken}"]`)
    expect(brokenLogo).toBeInTheDocument()
    if (!brokenLogo) throw new Error('Expected custom logo before image error')
    fireEvent.error(brokenLogo)
    expect(container.querySelector(`img[src="${broken}"]`)).not.toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'VSPH' })).toBeVisible()
    expect(screen.getByText('Example Academy')).toBeVisible()
    rerender(<MemoryRouter><Login /></MemoryRouter>)
    expect(container.querySelector(`img[src="${broken}"]`)).not.toBeInTheDocument()

    vi.mocked(useTenant).mockReturnValue({
      ...defaultTenant,
      tenant: { ...tenant, logo_url: replacement },
    })
    rerender(<MemoryRouter><Login /></MemoryRouter>)
    const newLogo = container.querySelector(`img[src="${replacement}"]`)
    expect(newLogo).toBeInTheDocument()
    expect(newLogo).toHaveAttribute('draggable', 'false')
    expect(newLogo).toHaveClass('select-none')
    expect(screen.queryByRole('img', { name: 'VSPH' })).not.toBeInTheDocument()
    expect(screen.getByText('Example Academy')).toBeVisible()

    vi.mocked(useTenant).mockReturnValue({ ...defaultTenant, tenant })
    rerender(<MemoryRouter><Login /></MemoryRouter>)
    expect(container.querySelector(`img[src="${broken}"]`)).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: 'VSPH' })).not.toBeInTheDocument()
  })

  it('renders the page without crashing', () => {
    const { container } = render(<MemoryRouter><Login /></MemoryRouter>)
    expect(container.firstChild).toBeTruthy()
  })
})
