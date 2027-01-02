// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, within, cleanup, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('@/lib/toastApi', () => ({
  showToast: vi.fn(),
  dismissToast: vi.fn(),
  getToasts: vi.fn().mockReturnValue([]),
  subscribeToasts: vi.fn().mockReturnValue(() => {}),
  withUploadToast: vi.fn(async (_label: string, action: () => Promise<unknown>) => action()),
}))

vi.mock('@/lib/api/organizations', () => ({
  createModuleNodeApi: vi.fn(),
  deleteModuleNodeApi: vi.fn(),
  getModuleNodeApi: vi.fn(),
  reorderChapterNodesApi: vi.fn(),
  reorderModuleNodesApi: vi.fn(),
}))

import { ProgramInner } from '../course-builder/CourseBuilderProgramInner'
import { createModuleNodeApi } from '@/lib/api/organizations'

beforeEach(() => {
  vi.clearAllMocks()
})

afterEach(() => cleanup())

describe('CourseBuilderProgramInner resource modal', () => {
  it('switches resource type, edits URL and outline, then cancels', async () => {
    const user = userEvent.setup()
    render(
      <ProgramInner
        programId="program-1"
        refresh={vi.fn()}
        requestConfirm={vi.fn(async () => true)}
        nodeEditLoading={null}
        setNodeEditLoading={vi.fn()}
        setNodeEditModal={vi.fn()}
      />,
    )

    await user.click(screen.getByRole('button', { name: /add item/i }))
    await user.click(screen.getByRole('menuitem', { name: /\+\s*resource/i }))

    const modal = screen.getByRole('dialog')
    expect(within(modal).getByText(/add resource/i)).toBeTruthy()

    // Switch type Link -> PDF via the type dropdown (menu renders in a portal)
    fireEvent.click(within(modal).getByRole('button', { name: /^link$/i }))
    fireEvent.click(screen.getByRole('button', { name: /^pdf$/i }))
    expect(within(modal).getByRole('button', { name: /^pdf$/i })).toBeTruthy()

    const urlInput = within(modal).getByLabelText(/^url$/i)
    fireEvent.change(urlInput, { target: { value: 'https://example.com/a.pdf' } })
    expect((urlInput as HTMLInputElement).value).toBe('https://example.com/a.pdf')

    const outline = within(modal).getByLabelText(/quick outline/i)
    fireEvent.change(outline, { target: { value: 'outline x' } })
    expect((outline as HTMLInputElement).value).toBe('outline x')

    // Cancel closes (covers cancel handler)
    fireEvent.click(within(modal).getByRole('button', { name: /^cancel$/i }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('uploads a file for an API-backed resource without requiring a URL', async () => {
    const user = userEvent.setup()
    const refreshCurriculum = vi.fn(async () => {})
    render(
      <ProgramInner
        programId="program-1"
        orgId="org-1"
        effectiveCourseId="course-1"
        apiCurriculum={{
          orgId: 'org-1',
          moduleId: 'mod-1',
          chapterId: 5,
          nodesInModule: 0,
          refresh: refreshCurriculum,
        }}
        refresh={vi.fn()}
        requestConfirm={vi.fn(async () => true)}
        nodeEditLoading={null}
        setNodeEditLoading={vi.fn()}
        setNodeEditModal={vi.fn()}
      />,
    )

    await user.click(screen.getByRole('button', { name: /add item/i }))
    await user.click(screen.getByRole('menuitem', { name: /\+\s*resource/i }))

    const modal = screen.getByRole('dialog')
    fireEvent.change(within(modal).getByLabelText(/title/i), { target: { value: 'Uploaded PDF' } })
    fireEvent.click(within(modal).getByRole('button', { name: /^link$/i }))
    fireEvent.click(screen.getByRole('button', { name: /^pdf$/i }))

    const file = new File(['pdf-bytes'], 'lesson.pdf', { type: 'application/pdf' })
    fireEvent.change(within(modal).getByLabelText(/upload file/i), { target: { files: [file] } })
    fireEvent.click(within(modal).getByRole('button', { name: /^add$/i }))

    await waitFor(() => {
      expect(vi.mocked(createModuleNodeApi)).toHaveBeenCalledWith(
        'org-1',
        'course-1',
        'mod-1',
        expect.objectContaining({
          title: 'Uploaded PDF',
          learning_material_content_type: 'PDF',
          learning_material_content_file: file,
          chapter: 5,
        }),
      )
    })
    const payload = vi.mocked(createModuleNodeApi).mock.calls.at(-1)?.[3]
    expect(payload?.learning_material_content_url).toBeUndefined()
    await waitFor(() => expect(refreshCurriculum).toHaveBeenCalled())
  })

  it('task modal can be closed via X (onClose handler)', async () => {
    const user = userEvent.setup()
    render(
      <ProgramInner
        programId="program-1"
        refresh={vi.fn()}
        requestConfirm={vi.fn(async () => true)}
        nodeEditLoading={null}
        setNodeEditLoading={vi.fn()}
        setNodeEditModal={vi.fn()}
      />,
    )

    await user.click(screen.getByRole('button', { name: /add item/i }))
    await user.click(screen.getByRole('menuitem', { name: /\+\s*task/i }))
    const modal = screen.getByRole('dialog')
    fireEvent.click(within(modal).getByRole('button', { name: /^close$/i }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})

