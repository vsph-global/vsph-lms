// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import TrackedVideoPlayer from '../courses/components/TrackedVideoPlayer'
import * as orgApi from '../../../lib/api/organizations'

vi.mock('../../../lib/api/organizations', () => ({
  getVideoProgressApi: vi.fn(),
  saveVideoProgressApi: vi.fn(),
}))

vi.mock('../../../lib/auth', () => ({
  getStoredToken: vi.fn(() => 'jwt-token'),
}))

const savedProgress = {
  watch_seconds: 30,
  completion_percentage: 30,
  last_position_seconds: 30,
  video_duration_seconds: 100,
  is_completed: false,
  first_watched_at: '2026-01-01T00:00:00Z',
  last_watched_at: '2026-01-01T00:00:00Z',
  threshold_percentage: 90,
  node_completed: false,
}

describe('TrackedVideoPlayer', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(orgApi.getVideoProgressApi).mockResolvedValue(savedProgress)
  })

  it('resumes, reports progress on pause, and notifies when the node completes', async () => {
    const onNodeCompleted = vi.fn()
    vi.mocked(orgApi.saveVideoProgressApi).mockResolvedValue({
      ...savedProgress,
      watch_seconds: 100,
      completion_percentage: 100,
      last_position_seconds: 100,
      is_completed: true,
      node_completed: true,
    })

    render(
      <TrackedVideoPlayer
        orgId="1"
        courseId="2"
        moduleId="3"
        nodeId={4}
        title="Lesson video"
        url="https://example.com/lesson.mp4"
        isDone={false}
        onNodeCompleted={onNodeCompleted}
      />,
    )

    const video = await screen.findByTitle('Lesson video') as HTMLVideoElement
    Object.defineProperty(video, 'duration', { configurable: true, value: 100 })
    fireEvent.loadedMetadata(video)
    expect(video.currentTime).toBe(30)

    Object.defineProperty(video, 'currentTime', {
      configurable: true,
      writable: true,
      value: 50,
    })
    fireEvent.pause(video)

    await waitFor(() => {
      expect(orgApi.saveVideoProgressApi).toHaveBeenCalledWith(
        '1', '2', '3', 4,
        expect.objectContaining({
          last_position_seconds: 50,
          video_duration_seconds: 100,
        }),
      )
    })
    await waitFor(() => expect(onNodeCompleted).toHaveBeenCalledTimes(1))
    expect(screen.getByText('Video completed')).toBeDefined()
  })

  it('leaves S3 signed video URLs unchanged', async () => {
    const signedUrl =
      'https://vsph-lms-media-prod.s3.ap-south-1.amazonaws.com/media/lesson.mp4?X-Amz-Signature=abc'
    render(
      <TrackedVideoPlayer
        orgId="1"
        courseId="2"
        moduleId="3"
        nodeId={4}
        title="S3 video"
        url={signedUrl}
        isDone={false}
      />,
    )

    const video = await screen.findByTitle('S3 video')
    expect(video.getAttribute('src')).toBe(signedUrl)
  })

  it('appends the token only to local LMS media URLs', async () => {
    render(
      <TrackedVideoPlayer
        orgId="1"
        courseId="2"
        moduleId="3"
        nodeId={4}
        title="Local video"
        url="http://localhost/lms/media/lesson.mp4"
        isDone={false}
      />,
    )

    const video = await screen.findByTitle('Local video')
    expect(video.getAttribute('src')).toBe(
      'http://localhost/lms/media/lesson.mp4?access_token=jwt-token',
    )
  })
})
