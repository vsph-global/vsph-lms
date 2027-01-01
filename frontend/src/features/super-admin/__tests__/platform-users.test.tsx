// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, fireEvent, cleanup, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

const mockGetUsersPaginatedApi = vi.fn()
const mockGetUserByIdApi = vi.fn()
const mockCreateUserApi = vi.fn()
const mockUpdateUserApi = vi.fn()
const mockDeleteUserApi = vi.fn()
const mockReinviteUserApi = vi.fn()
const mockBulkUploadUsersApi = vi.fn()
const mockGetRolesApi = vi.fn()
const mockGetOrganizationsApi = vi.fn()
const mockShowToast = vi.fn()

vi.mock('@/lib/api/users', () => ({
  getUsersPaginatedApi: (...args: unknown[]) => mockGetUsersPaginatedApi(...args),
  getUserByIdApi: (...args: unknown[]) => mockGetUserByIdApi(...args),
  createUserApi: (...args: unknown[]) => mockCreateUserApi(...args),
  updateUserApi: (...args: unknown[]) => mockUpdateUserApi(...args),
  deleteUserApi: (...args: unknown[]) => mockDeleteUserApi(...args),
  reinviteUserApi: (...args: unknown[]) => mockReinviteUserApi(...args),
  bulkUploadUsersApi: (...args: unknown[]) => mockBulkUploadUsersApi(...args),
  getRolesApi: (...args: unknown[]) => mockGetRolesApi(...args),
}))

vi.mock('@/lib/api/organizations', () => ({
  getOrganizationsApi: (...args: unknown[]) => mockGetOrganizationsApi(...args),
}))

vi.mock('@/lib/toastApi', () => ({
  showToast: (...args: unknown[]) => mockShowToast(...args),
}))

const org = {
  id: '1',
  name: 'Acme Academy',
  slug: 'acme-academy',
  contact_email: 'contact@acme.edu',
  is_active: true,
}

const user = {
  id: 'u1',
  email: 'teacher@acme.edu',
  first_name: 'Tina',
  last_name: 'Trainer',
  phone_number: '12345',
  profile_picture: null,
  is_active: true,
  status: 'active',
  is_superuser: false,
  date_joined: '2026-01-01T00:00:00Z',
  roles: ['teacher'],
  organizations: [{ org_id: 1, name: 'Acme Academy', role: 'teacher', roles: ['teacher'] }],
  reinvite_count: 0,
  last_invited_at: null,
}

const pendingUser = {
  ...user,
  id: 'u2',
  email: 'pending@acme.edu',
  first_name: 'Pat',
  last_name: 'Pending',
  is_active: false,
  status: 'pending',
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('Super Admin users directory', () => {
  it('lists users, filters by role/org and creates an invited user', async () => {
    mockGetUsersPaginatedApi.mockResolvedValue({
      count: 1,
      results: [user],
    })
    mockGetOrganizationsApi.mockResolvedValue([org])
    mockGetRolesApi.mockResolvedValue([
      { id: 2, name: 'teacher', description: 'Teacher' },
      { id: 3, name: 'student', description: 'Student' },
      { id: 1, name: 'superadmin', description: 'Super Admin' },
    ])
    mockCreateUserApi.mockResolvedValue({ ...user, id: 'u3', email: 'new@acme.edu' })

    const { default: Users } = await import('../users/Users')
    render(
      <MemoryRouter>
        <Users />
      </MemoryRouter>,
    )

    expect(await screen.findByText('teacher@acme.edu')).toBeTruthy()
    expect(mockGetUsersPaginatedApi).toHaveBeenCalledWith(
      { search: undefined, role: undefined, organization: undefined },
      1,
    )

    fireEvent.change(screen.getByLabelText('Filter by role'), { target: { value: 'teacher' } })
    await waitFor(() =>
      expect(mockGetUsersPaginatedApi).toHaveBeenLastCalledWith(
        { search: undefined, role: 'teacher', organization: undefined },
        1,
      ),
    )

    fireEvent.click(screen.getByRole('button', { name: /New User/i }))
    expect(await screen.findByRole('heading', { name: 'New User' })).toBeTruthy()
    expect(
      within(screen.getByLabelText(/^Role/)).getByRole('option', { name: 'Super Admin' }),
    ).toBeTruthy()
    fireEvent.change(screen.getByLabelText(/^First Name/), { target: { value: 'New' } })
    fireEvent.change(screen.getByLabelText(/^Last Name/), { target: { value: 'Person' } })
    fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: 'new@acme.edu' } })
    fireEvent.change(screen.getByLabelText(/^Role/), { target: { value: '2' } })
    fireEvent.change(screen.getByLabelText(/^Organization/), { target: { value: '1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create User' }))

    await waitFor(() =>
      expect(mockCreateUserApi).toHaveBeenCalledWith({
        email: 'new@acme.edu',
        first_name: 'New',
        last_name: 'Person',
        phone_number: '',
        profile_picture: null,
        role_id: 2,
        organization_id: 1,
      }),
    )
  })

  it.each([
    { role: 'org_admin', roleName: 'Organization Admin', roleId: 4 },
    { role: 'student', roleName: 'Student', roleId: 3 },
    { role: 'superadmin', roleName: 'Super Admin', roleId: 1 },
  ])('creates $role with only its allowed scope and a retryable delivery error', async ({ role, roleName, roleId }) => {
    mockGetUsersPaginatedApi.mockResolvedValue({ count: 0, results: [] })
    mockGetOrganizationsApi.mockResolvedValue([org])
    mockGetRolesApi.mockResolvedValue([
      { id: 1, name: 'superadmin', description: 'Super Admin' },
      { id: 2, name: 'teacher', description: 'Teacher' },
      { id: 3, name: 'student', description: 'Student' },
      { id: 4, name: 'org_admin', description: 'Organization Admin' },
    ])
    mockCreateUserApi
      .mockRejectedValueOnce(new Error('Invitation email could not be sent. Please try again.'))
      .mockResolvedValueOnce({ ...pendingUser, roles: [role] })
    const { default: Users } = await import('../users/Users')
    render(<MemoryRouter><Users /></MemoryRouter>)
    await screen.findByText('No users found.')
    fireEvent.click(screen.getByRole('button', { name: /New User/i }))
    const select = screen.getByLabelText(/^Role/)
    await waitFor(() => expect(within(select).getByRole('option', { name: roleName })).toBeTruthy())
    fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: 'target@acme.edu' } })
    fireEvent.change(screen.getByLabelText(/^Organization/), { target: { value: '1' } })
    fireEvent.change(select, { target: { value: String(roleId) } })
    if (role === 'superadmin') {
      expect(screen.queryByLabelText(/^Organization/)).toBeNull()
      expect(screen.getByText(/platform-wide access/)).toBeTruthy()
    }
    const button = screen.getByRole('button', { name: 'Create User' })
    fireEvent.click(button)
    expect(await screen.findByRole('alert')).toHaveTextContent('Invitation email could not be sent.')
    expect(mockShowToast).not.toHaveBeenCalledWith(expect.any(String), 'success')
    const expected = {
      email: 'target@acme.edu', first_name: '', last_name: '', phone_number: '', profile_picture: null,
      role_id: roleId, ...(role === 'superadmin' ? {} : { organization_id: 1 }),
    }
    expect(mockCreateUserApi).toHaveBeenLastCalledWith(expected)
    fireEvent.click(button)
    await waitFor(() => expect(mockCreateUserApi).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(mockShowToast).toHaveBeenCalledWith('User created. Invitation email accepted for delivery.', 'success'))
    expect(mockCreateUserApi).toHaveBeenLastCalledWith(expected)
  })

  it('bulk uploads users from a CSV file', async () => {
    mockGetUsersPaginatedApi.mockResolvedValue({ count: 0, results: [] })
    mockGetOrganizationsApi.mockResolvedValue([org])
    mockGetRolesApi.mockResolvedValue([
      { id: 2, name: 'teacher', description: 'Teacher' },
      { id: 3, name: 'student', description: 'Student' },
    ])
    mockBulkUploadUsersApi.mockResolvedValue({
      created_count: 2,
      users: [],
      invitation_delivery: { accepted_count: 2, failed_count: 0, failed_users: [] },
    })

    const { default: Users } = await import('../users/Users')
    render(
      <MemoryRouter>
        <Users />
      </MemoryRouter>,
    )

    expect(await screen.findByText('No users found.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Bulk Upload/i }))
    expect(await screen.findByRole('heading', { name: 'Bulk Upload Users' })).toBeTruthy()
    const orgSelect = screen.getByLabelText(/^Organization/)
    await waitFor(() =>
      expect(within(orgSelect).getByRole('option', { name: 'Acme Academy' })).toBeTruthy(),
    )

    fireEvent.change(screen.getByLabelText(/^Role/), { target: { value: '2' } })
    fireEvent.change(orgSelect, { target: { value: '1' } })
    const file = new File(
      ['email,first_name,last_name\nbulk1@acme.edu,Bulk,One\n'],
      'users.csv',
      { type: 'text/csv' },
    )
    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement
    fireEvent.change(fileInput, { target: { files: [file] } })
    fireEvent.click(screen.getByRole('button', { name: 'Upload' }))

    await waitFor(() => expect(mockBulkUploadUsersApi).toHaveBeenCalledWith(file, 2, 1))
    await waitFor(() =>
      expect(mockShowToast).toHaveBeenCalledWith('2 users created. 2 invitation(s) accepted for delivery.', 'success'),
    )
  })
  it('reports failed invitation recipients without allowing duplicate upload', async () => {
    mockGetUsersPaginatedApi.mockResolvedValue({ count: 0, results: [] })
    mockGetOrganizationsApi.mockResolvedValue([org])
    mockGetRolesApi.mockResolvedValue([
      { id: 2, name: 'teacher', description: 'Teacher' },
      { id: 1, name: 'superadmin', description: 'Super Admin' },
    ])
    mockBulkUploadUsersApi.mockResolvedValue({
      created_count: 2,
      users: [],
      invitation_delivery: { accepted_count: 1, failed_count: 1, failed_users: [{ id: 'u2', email: 'failed@acme.edu' }] },
    })
    const { default: Users } = await import('../users/Users')
    render(<MemoryRouter><Users /></MemoryRouter>)
    await screen.findByText('No users found.')
    fireEvent.click(screen.getByRole('button', { name: /Bulk Upload/i }))
    const select = screen.getByLabelText(/^Role/)
    await waitFor(() => expect(within(select).getByRole('option', { name: 'Teacher' })).toBeTruthy())
    expect(within(select).queryByRole('option', { name: 'Super Admin' })).toBeNull()
    fireEvent.change(select, { target: { value: '2' } })
    fireEvent.change(screen.getByLabelText(/^Organization/), { target: { value: '1' } })
    const file = new File(['email,first_name,last_name\nfailed@acme.edu,A,B'], 'users.csv', { type: 'text/csv' })
    fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: [file] } })
    fireEvent.click(screen.getByRole('button', { name: 'Upload' }))
    expect(await screen.findByText('failed@acme.edu')).toBeTruthy()
    expect(screen.getByText(/1 invitation\(s\) accepted for delivery. 1 could not be sent./)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Upload' })).toBeNull()
    expect(mockShowToast).not.toHaveBeenCalledWith(expect.any(String), 'success')
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
    await waitFor(() => expect(mockGetUsersPaginatedApi).toHaveBeenCalledTimes(2))
  })

})

describe('Super Admin user detail', () => {
  it('edits profile/status, reinvites pending users and deletes', async () => {
    mockGetUserByIdApi.mockResolvedValue(pendingUser)
    mockUpdateUserApi.mockResolvedValue({ ...pendingUser, first_name: 'Updated' })
    mockReinviteUserApi.mockResolvedValue({
      detail: 'Reinvite sent successfully.',
      reinvite_count: 1,
      last_invited_at: '2026-01-02T00:00:00Z',
    })
    mockDeleteUserApi.mockResolvedValue(undefined)

    const { default: UserDetail } = await import('../users/UserDetail')
    render(
      <MemoryRouter initialEntries={['/super-admin/users/u2']}>
        <Routes>
          <Route path="/super-admin/users" element={<div>users list</div>} />
          <Route path="/super-admin/users/:userId" element={<UserDetail />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Pat Pending')).toBeTruthy()
    expect(screen.getByText('Acme Academy — teacher')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /Edit/i }))
    fireEvent.change(screen.getByLabelText('First Name'), { target: { value: 'Updated' } })
    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'inactive' } })
    fireEvent.click(screen.getByRole('button', { name: /Save Changes/i }))
    await waitFor(() =>
      expect(mockUpdateUserApi).toHaveBeenCalledWith('u2', {
        first_name: 'Updated',
        last_name: 'Pending',
        phone_number: '12345',
        status: 'inactive',
      }),
    )

    fireEvent.click(screen.getByRole('button', { name: /Reinvite/i }))
    await waitFor(() => expect(mockReinviteUserApi).toHaveBeenCalledWith('u2'))

    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Delete User' }))
    await waitFor(() => expect(mockDeleteUserApi).toHaveBeenCalledWith('u2'))
    expect(await screen.findByText('users list')).toBeTruthy()
  })
})
