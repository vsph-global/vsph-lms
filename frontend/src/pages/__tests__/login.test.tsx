// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import type { LoginResponse } from '@/lib/api/auth'


vi.mock('@/lib/constants', () => ({
  ROLE_PATHS: {
    institute_admin: '/org-admin',
    trainer: '/trainer',
    student: '/student',
  },
}))

vi.mock('@/lib/toastApi', () => ({
  showToast: vi.fn(),
  dismissToast: vi.fn(),
  getToasts: vi.fn().mockReturnValue([]),
  subscribeToasts: vi.fn().mockReturnValue(() => {}),
}))

vi.mock('@/lib/auditLog', () => ({
  appendLoginAudit: vi.fn(),
}))

vi.mock('@/lib/api/auth', () => ({
  loginApi: vi.fn(),
}))

vi.mock('@/lib/auth', () => ({
  setStoredOrganizations: vi.fn(),
  setStoredUser: vi.fn(),
  setStoredToken: vi.fn(),
  setStoredRefreshToken: vi.fn(),
}))

import { showToast } from '@/lib/toastApi'
import { loginApi } from '@/lib/api/auth'
import * as auth from '@/lib/auth'
import Login from '@/features/auth/pages/Login'

// Login navigates with a full page load (window.location.replace) so the app
// re-bootstraps with the new session; stub it since jsdom can't navigate.
const replaceMock = vi.fn()
const originalLocation = window.location

beforeEach(() => {
  vi.clearAllMocks()
  vi.spyOn(console, 'log').mockImplementation(() => {})
  Object.defineProperty(window, 'location', {
    configurable: true,
    value: { ...originalLocation, replace: replaceMock },
  })
})

afterEach(() => {
  cleanup()
  Object.defineProperty(window, 'location', { configurable: true, value: originalLocation })
  vi.restoreAllMocks()
})

function makeLoginResponse(user: Partial<LoginResponse['user']>): LoginResponse {
  return {
    access: 'a',
    refresh: 'r',
    user: {
      id: 'u1',
      email: 'x@test.com',
      username: 'x',
      first_name: 'X',
      last_name: 'Y',
      phone_number: null,
      profile_picture: null,
      is_active: true,
      is_superuser: false,
      date_joined: '2024-01-01',
      roles: ['student'],
      organizations: [{ id: 1, name: 'Org', role: 'student' }],
      ...user,
    },
  }
}

function renderLogin() {
  return render(
    <MemoryRouter>
      <Login />
    </MemoryRouter>,
  )
}

function submit(email: string, password: string) {
  fireEvent.change(screen.getByLabelText(/email/i), { target: { value: email } })
  // Anchored: the password-visibility toggle also carries an accessible name
  // containing "password" ("Show password"), so match the field's exact label.
  fireEvent.change(screen.getByLabelText(/^password$/i), { target: { value: password } })
  fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }))
}

describe('Login', () => {
  it('validates missing fields inline, focuses the first invalid field and clears each error on edit', () => {
    renderLogin()
    const email = screen.getByLabelText(/^email$/i)
    const password = screen.getByLabelText(/^password$/i)
    const signIn = screen.getByRole('button', { name: /^sign in$/i })
    fireEvent.click(signIn)

    expect(email).toHaveAttribute('aria-invalid', 'true')
    expect(email).toHaveAccessibleDescription('Enter your email address.')
    expect(screen.getByText('Enter your email address.')).toBeVisible()
    expect(password).toHaveAttribute('aria-invalid', 'true')
    expect(password).toHaveAccessibleDescription('Enter your password.')
    expect(screen.getByText('Enter your password.')).toBeVisible()
    expect(email).toHaveFocus()
    expect(loginApi).not.toHaveBeenCalled()
    expect(showToast).not.toHaveBeenCalled()

    fireEvent.change(email, { target: { value: 'user@example.com' } })
    expect(email).not.toHaveAttribute('aria-invalid', 'true')
    expect(screen.queryByText('Enter your email address.')).not.toBeInTheDocument()
    expect(password).toHaveAttribute('aria-invalid', 'true')
    fireEvent.click(signIn)
    expect(password).toHaveFocus()

    fireEvent.change(password, { target: { value: 'secret-value' } })
    expect(password).not.toHaveAttribute('aria-invalid', 'true')
    expect(screen.queryByText('Enter your password.')).not.toBeInTheDocument()
  })

  it('shows an accessible invalid email message before calling the API', () => {
    renderLogin()
    submit('not-an-email', 'p')
    const email = screen.getByLabelText(/^email$/i)
    expect(email).toHaveAttribute('aria-invalid', 'true')
    expect(email).toHaveAccessibleDescription('Enter a valid email address.')
    expect(screen.getByText('Enter a valid email address.')).toBeVisible()
    expect(email).toHaveFocus()
    expect(loginApi).not.toHaveBeenCalled()
  })

  it('toggles password visibility', () => {
    renderLogin()
    const password = screen.getByLabelText(/^password$/i)
    expect(password).toHaveAttribute('type', 'password')
    fireEvent.change(password, { target: { value: 'secret-value' } })
    const toggle = screen.getByRole('button', { name: 'Show password' })
    expect(toggle).toHaveAttribute('aria-controls', 'password')
    expect(toggle).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(toggle)
    expect(screen.getByRole('button', { name: 'Show password' })).toBe(toggle)
    expect(toggle).toHaveAttribute('aria-pressed', 'true')
    expect(password).toHaveAttribute('type', 'text')
    expect(password).toHaveValue('secret-value')
    fireEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-pressed', 'false')
    expect(password).toHaveAttribute('type', 'password')
    expect(password).toHaveValue('secret-value')
    expect(loginApi).not.toHaveBeenCalled()
  })

  it('keeps login failures visible and announced without discarding inputs', async () => {
    vi.mocked(loginApi).mockRejectedValueOnce(new Error('bad creds'))
    renderLogin()
    submit('a@test.com', 'p')
    const alert = screen.getByRole('alert')
    await waitFor(() => expect(alert).toHaveTextContent('bad creds'))
    expect(alert).toBeVisible()
    expect(screen.getByLabelText(/^email$/i)).toHaveValue('a@test.com')
    expect(screen.getByLabelText(/^password$/i)).toHaveValue('p')
    expect(showToast).not.toHaveBeenCalled()
    expect(replaceMock).not.toHaveBeenCalled()
  })

  it('keeps the submit action focusable and blocks repeat submissions until login settles', async () => {
    let rejectLogin!: (error: Error) => void
    vi.mocked(loginApi).mockReturnValueOnce(new Promise<LoginResponse>((_, reject) => {
      rejectLogin = reject
    }))
    renderLogin()
    const signIn = screen.getByRole('button', { name: /^sign in$/i })
    signIn.focus()
    submit('a@test.com', 'p')

    const pendingButton = screen.getByRole('button', { name: /signing in/i })
    expect(pendingButton).not.toBeDisabled()
    expect(pendingButton).toHaveAttribute('aria-disabled', 'true')
    expect(pendingButton).toHaveAttribute('aria-busy', 'true')
    expect(pendingButton).toHaveFocus()
    fireEvent.click(pendingButton)
    fireEvent.submit(screen.getByRole('form', { name: 'Sign in to LMS' }))
    expect(loginApi).toHaveBeenCalledTimes(1)

    rejectLogin(new Error('bad creds'))
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('bad creds')
      const settledButton = screen.getByRole('button', { name: /^sign in$/i })
      expect(settledButton).toBeEnabled()
      expect(settledButton).not.toHaveAttribute('aria-disabled', 'true')
      expect(settledButton).not.toHaveAttribute('aria-busy', 'true')
      expect(settledButton).toHaveFocus()
    })
  })

  it('navigates immediately for single-role login', async () => {
    vi.mocked(loginApi).mockResolvedValueOnce(makeLoginResponse({}))
    renderLogin()
    submit('x@test.com', 'p')

    await waitFor(() => {
      expect(vi.mocked(auth.setStoredToken)).toHaveBeenCalledWith('a')
      expect(replaceMock).toHaveBeenCalledWith('/lms/student/home')
    })
  })

  it('opens role chooser for multi-role login and navigates on selection', async () => {
    vi.mocked(loginApi).mockResolvedValueOnce(
      makeLoginResponse({
        email: 'm@test.com',
        username: 'm',
        first_name: 'M',
        last_name: 'R',
        roles: ['org_admin', 'student'],
      }),
    )
    renderLogin()
    submit('m@test.com', 'p')

    const dialog = await screen.findByRole('dialog', { name: 'Continue as' })
    expect(dialog).toHaveAccessibleDescription(/pick a workspace to enter/i)
    await waitFor(() => expect(dialog).toContainElement(document.activeElement as HTMLElement))
    fireEvent.click(screen.getByRole('button', { name: /organization admin/i }))
    expect(replaceMock).toHaveBeenCalledWith('/lms/org-admin/home')
  })


  it('moves focus to the new dialog heading while choosing a role and organization', async () => {
    const longOrgName = `Second Org ${'TrainingCenter'.repeat(12)}`
    vi.mocked(loginApi).mockResolvedValueOnce(makeLoginResponse({
      roles: ['org_admin', 'student'],
      organizations: [
        { id: 1, name: 'First Org', role: 'org_admin' },
        { id: 2, name: longOrgName, role: 'org_admin', logo: '/media/qa-second-org.svg' },
      ],
    }))
    renderLogin()
    submit('x@test.com', 'p')

    await screen.findByRole('dialog', { name: 'Continue as' })
    fireEvent.click(screen.getByRole('button', { name: /organization admin/i }))
    expect(screen.getByRole('dialog', { name: 'Select organization' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Select organization' })).toHaveFocus()

    fireEvent.click(screen.getByRole('button', { name: /back to roles/i }))
    expect(screen.getByRole('heading', { name: 'Continue as' })).toHaveFocus()
    fireEvent.click(screen.getByRole('button', { name: /organization admin/i }))
    const secondOrg = screen.getByRole('button', { name: /second org/i })
    const orgLogo = secondOrg.querySelector('img')
    expect(orgLogo).toHaveAttribute('src', 'http://localhost:3000/media/qa-second-org.svg')
    expect(orgLogo).toHaveAttribute('alt', '')
    expect(orgLogo).toHaveAttribute('draggable', 'false')
    expect(orgLogo).toHaveClass('select-none')
    if (!orgLogo) throw new Error('Expected resolved organization logo')
    expect(fireEvent.dragStart(orgLogo)).toBe(false)
    fireEvent.error(orgLogo)
    expect(secondOrg.querySelector('img')).not.toBeInTheDocument()
    expect(screen.getByText(longOrgName)).toBeVisible()
    expect(secondOrg).toHaveAccessibleName(new RegExp(longOrgName))
    fireEvent.click(secondOrg)

    expect(auth.setStoredOrganizations).toHaveBeenLastCalledWith([
      expect.objectContaining({ id: 2, name: longOrgName }),
      expect.objectContaining({ id: 1, name: 'First Org' }),
    ])
    expect(replaceMock).toHaveBeenCalledWith('/lms/org-admin/home')
  })
})
