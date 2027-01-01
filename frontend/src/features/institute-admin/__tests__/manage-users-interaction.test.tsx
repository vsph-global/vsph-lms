// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, vi, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor, cleanup, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import React from 'react'

// ── Mocks ────────────────────────────────────────────────────────────────────

vi.mock('@/lib/api/organizations', () => ({
  getStaffApi: vi.fn().mockResolvedValue([
    {
      id: '1',
      user_detail: { id: 'u1', first_name: 'Alice', last_name: 'Smith', email: 'alice@test.com', status: 'active', is_active: true },
      role_detail: { name: 'teacher' },
      is_active: true,
      assigned_courses_detail: [{ id: 20, title: 'Math 101' }],
    },
  ]),
  getStaffByIdApi: vi.fn().mockResolvedValue({}),
  createStaffApi: vi.fn().mockResolvedValue({}),
  updateStaffApi: vi.fn().mockResolvedValue({}),
  deleteStaffApi: vi.fn().mockResolvedValue(undefined),
  bulkUploadStaffApi: vi.fn().mockResolvedValue({}),
  getBatchesApi: vi.fn().mockResolvedValue([{ id: '10', name: 'Batch A', courses_detail: [{ id: 20, title: 'Math 101' }] }]),
  getStudentsApi: vi.fn().mockResolvedValue({ results: [], count: 0 }),
  getOrgStudentsApi: vi.fn().mockResolvedValue({
    results: [
      {
        id: '42',
        student: 'uuid-1',
        student_detail: { first_name: 'Bob', last_name: 'Doe', email: 'bob@test.com', status: 'active' },
        batch: '10',
        is_active: true,
      },
    ],
    count: 1,
  }),
  getStudentByIdApi: vi.fn().mockResolvedValue({}),
  getOrgStudentByIdApi: vi.fn().mockResolvedValue({}),
  addStudentApi: vi.fn().mockResolvedValue({}),
  removeStudentApi: vi.fn().mockResolvedValue(undefined),
  deleteOrgStudentApi: vi.fn().mockResolvedValue(undefined),
  updateStudentApi: vi.fn().mockResolvedValue({}),
  updateOrgStudentApi: vi.fn().mockResolvedValue({}),
}))

vi.mock('@/lib/api/users', () => ({
  reinviteUserApi: vi.fn().mockResolvedValue({}),
}))

vi.mock('@/lib/auth', () => ({
  getStoredOrganizations: vi.fn().mockReturnValue([{ id: 1, name: 'Test Org' }]),
}))

vi.mock('@/lib/toastApi', () => ({
  showToast: vi.fn(),
}))

vi.mock('@/features/institute-admin/useStoreRefresh', () => ({
  useStoreRefresh: vi.fn().mockReturnValue(vi.fn()),
}))

import ManageUsers from '../people/ManageUsers'
import { getBatchesApi, getOrgStudentByIdApi, getStaffByIdApi, addStudentApi, createStaffApi, bulkUploadStaffApi } from '@/lib/api/organizations'
import { reinviteUserApi } from '@/lib/api/users'
import { showToast } from '@/lib/toastApi'

async function renderManageUsers() {
  return render(
    <MemoryRouter>
      <ManageUsers />
    </MemoryRouter>,
  )
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('ManageUsers – shell', () => {
  it('renders the Manage Users heading and both tabs', async () => {
    await renderManageUsers()
    expect(screen.getByRole('heading', { name: /manage users/i })).toBeTruthy()
    expect(screen.getByRole('button', { name: /trainers/i })).toBeTruthy()
    expect(screen.getByRole('button', { name: /students/i })).toBeTruthy()
  })

  it('shows the trainers tab by default with its create action', async () => {
    await renderManageUsers()
    expect(screen.getByRole('button', { name: /create trainer/i })).toBeTruthy()
    await waitFor(() => expect(screen.getByText('Alice Smith')).toBeTruthy())
  })

  it('switches to the students tab and loads students', async () => {
    await renderManageUsers()
    fireEvent.click(screen.getByRole('button', { name: /^students$/i }))

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /create student/i })).toBeTruthy()
    })
    await waitFor(() => expect(screen.getByText('Bob Doe')).toBeTruthy())
  })
})

describe('ManageUsers – credential setup', () => {
  it('creates an org-wide student without requiring any batch and preserves a failed invite for retry', async () => {
    vi.mocked(getBatchesApi).mockResolvedValueOnce([])
    vi.mocked(addStudentApi)
      .mockRejectedValueOnce(new Error('Invitation email could not be sent. Please try again.'))
      .mockResolvedValueOnce({ id: 'new-student', status: 'pending' })
    await renderManageUsers()
    fireEvent.click(screen.getByRole('button', { name: /^students$/i }))
    await screen.findByText('Bob Doe')
    fireEvent.click(screen.getByRole('button', { name: /create student/i }))
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText(/First Name/), { target: { value: 'New' } })
    fireEvent.change(within(dialog).getByLabelText(/Last Name/), { target: { value: 'Learner' } })
    fireEvent.change(within(dialog).getByLabelText(/Email/), { target: { value: 'student@acme.edu' } })
    const submit = within(dialog).getByRole('button', { name: 'Create' })
    fireEvent.click(submit)
    await waitFor(() => expect(showToast).toHaveBeenCalledWith('Invitation email could not be sent. Please try again.', 'error'))
    expect(showToast).not.toHaveBeenCalledWith(expect.any(String), 'success')
    expect(addStudentApi).toHaveBeenCalledWith('1', { students: [{
      email: 'student@acme.edu', first_name: 'New', last_name: 'Learner',
      phone_number: undefined, student_id: undefined, batch_ids: undefined, course_id: undefined,
    }] })
    fireEvent.click(submit)
    await waitFor(() => expect(showToast).toHaveBeenCalledWith('Student created.', 'success'))
  })

  it('retries an unaccepted student invite using the fetched target user ID, not the stale list status', async () => {
    vi.mocked(getOrgStudentByIdApi).mockResolvedValueOnce({
      id: 'recipient-user-uuid', email: 'bob@test.com', first_name: 'Bob', last_name: 'Doe',
      status: 'pending', is_active: true, batch_ids: [10],
    })
    vi.mocked(reinviteUserApi)
      .mockRejectedValueOnce(new Error('Invitation email could not be sent. Please try again.'))
      .mockResolvedValueOnce({ detail: 'accepted', reinvite_count: 1, last_invited_at: '2027-01-01' })
    await renderManageUsers()
    fireEvent.click(screen.getByRole('button', { name: /^students$/i }))
    await screen.findByText('Bob Doe')
    fireEvent.click(screen.getByTitle('View details'))
    const button = await screen.findByRole('button', { name: 'Reinvite' })
    expect(within(screen.getByRole('dialog')).getByText('Pending')).toBeTruthy()
    fireEvent.click(button)
    await waitFor(() => expect(showToast).toHaveBeenCalledWith('Invitation email could not be sent. Please try again.', 'error'))
    expect(within(screen.getByRole('dialog')).getByText('Pending')).toBeTruthy()
    expect(reinviteUserApi).toHaveBeenCalledWith('recipient-user-uuid')
    fireEvent.click(button)
    await waitFor(() => expect(showToast).toHaveBeenCalledWith('Invitation email accepted for delivery.', 'success'))
    expect(within(screen.getByRole('dialog')).getByText('Reinvited')).toBeTruthy()
  })

  it('creates a trainer with the chosen recipient, role and organization only', async () => {
    await renderManageUsers()
    await screen.findByText('Alice Smith')
    fireEvent.click(screen.getByRole('button', { name: /create trainer/i }))
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText(/First Name/), { target: { value: 'New' } })
    fireEvent.change(within(dialog).getByLabelText(/Last Name/), { target: { value: 'Trainer' } })
    fireEvent.change(within(dialog).getByLabelText(/Email/), { target: { value: 'trainer@acme.edu' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Create' }))
    await waitFor(() => expect(createStaffApi).toHaveBeenCalledWith('1', {
      user_email: 'trainer@acme.edu', first_name: 'New', last_name: 'Trainer',
      phone_number: undefined, role_name: 'teacher', batches: undefined, assigned_courses: undefined, is_active: true,
    }))
  })

  it('retries a pending trainer invite against the underlying user UUID, not its membership ID', async () => {
    vi.mocked(getStaffByIdApi).mockResolvedValueOnce({
      id: 1, is_active: true, joined_at: '',
      user_detail: { id: 'trainer-user-uuid', email: 'alice@test.com', first_name: 'Alice', last_name: 'Smith', is_active: false, status: 'pending' },
      role_detail: { id: 2, name: 'teacher', description: '' },
    })
    vi.mocked(reinviteUserApi).mockResolvedValueOnce({
      detail: 'accepted', reinvite_count: 1, last_invited_at: '2027-01-01',
    })
    await renderManageUsers()
    await screen.findByText('Alice Smith')
    fireEvent.click(screen.getByTitle('View details'))
    fireEvent.click(await screen.findByRole('button', { name: 'Reinvite' }))
    await waitFor(() => expect(reinviteUserApi).toHaveBeenCalledWith('trainer-user-uuid'))
    await waitFor(() => expect(showToast).toHaveBeenCalledWith('Invitation email accepted for delivery.', 'success'))
  })
})

describe('Bulk invitation feedback', () => {
  it('warns if uploaded trainer invitations failed instead of claiming all were sent', async () => {
    const { default: Modal } = await import('../people/trainers/BulkUploadTrainersModal')
    const onUploaded = vi.fn()
    vi.mocked(bulkUploadStaffApi).mockResolvedValueOnce({ accepted_count: 1, failed_count: 1, skipped_count: 0 })
    render(<Modal open onClose={vi.fn()} orgId="1" batches={[]} onUploaded={onUploaded} />)
    const file = new File(['email,first_name,last_name\na@acme.edu,A,B'], 'trainers.csv', { type: 'text/csv' })
    fireEvent.change(document.querySelector('input[type="file"]')!, { target: { files: [file] } })
    fireEvent.click(screen.getByRole('button', { name: 'Upload' }))
    await waitFor(() => expect(showToast).toHaveBeenCalledWith(expect.stringContaining('1 invitation(s) could not be sent'), 'warning'))
    expect(showToast).not.toHaveBeenCalledWith(expect.any(String), 'success')
    expect(onUploaded).toHaveBeenCalledOnce()
  })

  it('keeps only failed student rows for retry after some accounts were saved', async () => {
    const { default: Modal } = await import('../people/students/BulkUploadStudentsModal')
    const onUploaded = vi.fn()
    vi.mocked(addStudentApi)
      .mockResolvedValueOnce({ id: 'created' })
      .mockRejectedValueOnce(new Error('Invitation email could not be sent.'))
      .mockResolvedValueOnce({ id: 'retried' })
    render(<Modal open onClose={vi.fn()} orgId="1" batches={[{ id: '10', name: 'A', courses: [] }]} fallbackBatchId="10" onUploaded={onUploaded} />)
    fireEvent.click(screen.getByRole('button', { name: 'CSV Paste' }))
    fireEvent.change(screen.getByLabelText('Paste CSV data'), { target: { value: 'email,first_name,last_name\ngood@acme.edu,A,B\nretry@acme.edu,C,D' } })
    fireEvent.click(screen.getByRole('button', { name: 'Upload' }))
    expect(await screen.findByText(/retry@acme.edu: Invitation email could not be sent/)).toBeTruthy()
    expect(addStudentApi).toHaveBeenCalledTimes(2)
    expect(showToast).toHaveBeenCalledWith('1 student(s) saved; 1 failed. Retry the failed rows only.', 'warning')
    fireEvent.click(screen.getByRole('button', { name: 'Retry failed rows' }))
    await waitFor(() => expect(onUploaded).toHaveBeenCalledWith(10))
    expect(addStudentApi).toHaveBeenCalledTimes(3)
    expect(addStudentApi).toHaveBeenLastCalledWith('1', { students: [expect.objectContaining({ email: 'retry@acme.edu' })] })
  })
})
