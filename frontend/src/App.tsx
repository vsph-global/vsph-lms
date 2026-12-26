// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { lazy, Suspense } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { TenantProvider } from '@/context/TenantContext'
import ToastContainer from '@/components/ui/Toast'
import ThemeManager from '@/components/ThemeManager'
import ProtectedRoute from '@/features/auth/ProtectedRoute'
import InstituteAdminLayout from '@/layouts/InstituteAdminLayout'
import InstructorLayout from '@/layouts/InstructorLayout'
import StudentLayout from '@/layouts/StudentLayout'
import SuperAdminLayout from '@/layouts/SuperAdminLayout'

const Login = lazy(() => import('@/features/auth/pages/Login'))
const ForgotPassword = lazy(() => import('@/features/auth/pages/ForgotPassword'))
const ResetPassword = lazy(() => import('@/features/auth/pages/ResetPassword'))
const SetPassword = lazy(() => import('@/features/auth/pages/SetPassword'))
const SuperAdminDashboard = lazy(() => import('@/features/super-admin/dashboard/Dashboard'))
const SuperAdminOrganizations = lazy(() => import('@/features/super-admin/organizations/Organizations'))
const SuperAdminOrganizationDetail = lazy(() => import('@/features/super-admin/organizations/OrganizationDetail'))
const SuperAdminUsers = lazy(() => import('@/features/super-admin/users/Users'))
const SuperAdminUserDetail = lazy(() => import('@/features/super-admin/users/UserDetail'))
const BatchDetail = lazy(() => import('@/features/institute-admin/batches/BatchDetail'))
const InstituteAdminDashboard = lazy(() => import('@/features/institute-admin/dashboard/Dashboard'))
const InstituteAdminManageUsers = lazy(() => import('@/features/institute-admin/people/ManageUsers'))
const InstituteAdminBatches = lazy(() => import('@/features/institute-admin/batches/Batches'))
const InstituteAdminCourseProgress = lazy(() => import('@/features/institute-admin/courses/CourseProgress'))
const InstituteAdminContent = lazy(() => import('@/features/institute-admin/content/Content'))
const InstituteAdminCourseBuilder = lazy(() => import('@/features/institute-admin/course-builder/CourseBuilder'))
const InstructorHome = lazy(() => import('@/features/instructor/dashboard/Home'))
const InstructorAssignedCourses = lazy(() => import('@/features/instructor/courses/AssignedCourses'))
const InstructorLearnerProgress = lazy(() => import('@/features/instructor/progress/LearnerProgress'))
const InstructorStudents = lazy(() => import('@/features/instructor/students/Students'))
const CourseDetail = lazy(() => import('@/features/instructor/courses/CourseDetail'))
const CreateTask = lazy(() => import('@/features/instructor/modals/CreateTask'))
const StudentHome = lazy(() => import('@/features/student/dashboard/Home'))
const StudentMyCourses = lazy(() => import('@/features/student/courses/MyCourses'))
const StudentProgress = lazy(() => import('@/features/student/progress/Progress'))
const Profile = lazy(() => import('@/features/shared/Profile'))
const ChangePassword = lazy(() => import('@/features/shared/ChangePassword'))
const Engage = lazy(() => import('@/features/shared/Engage'))
const InstructorReports = lazy(() => import('@/features/instructor/reports/Reports'))
const InstructorAssessments = lazy(() => import('@/features/instructor/assessments/Assessments'))
const AcademicSetup = lazy(() => import('@/features/institute-admin/settings/AcademicSetup'))
const AdminReporting = lazy(() => import('@/features/institute-admin/reports/Reporting'))
const AuditLogs = lazy(() => import('@/features/institute-admin/audit/AuditLogs'))
const AccountSettings = lazy(() => import('@/features/institute-admin/settings/AccountSettings'))

function App() {
  return (
    <TenantProvider>
      <ToastContainer />
      <BrowserRouter basename="/lms">
      <ThemeManager />
      <div className="h-screen flex flex-col">
      <div className="flex-1 min-h-0 overflow-auto">
      <Suspense
        fallback={
          <div className="flex h-full items-center justify-center" role="status" aria-label="Loading">
            <Loader2 className="h-8 w-8 animate-spin text-brand-teal" />
          </div>
        }
      >
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/set-password" element={<SetPassword />} />

        <Route
          path="/super-admin"
          element={
            <ProtectedRoute allowedRoles={['superadmin']}>
              <SuperAdminLayout />
            </ProtectedRoute>
          }
        >
          <Route index element={<Navigate to="/super-admin/home" replace />} />
          <Route path="home" element={<SuperAdminDashboard />} />
          <Route path="organizations" element={<SuperAdminOrganizations />} />
          <Route path="organizations/:orgId" element={<SuperAdminOrganizationDetail />} />
          <Route path="users" element={<SuperAdminUsers />} />
          <Route path="users/:userId" element={<SuperAdminUserDetail />} />
          <Route path="audit-logs" element={<AuditLogs platform />} />
        </Route>

        <Route
          path="/org-admin"
          element={
            <ProtectedRoute allowedRoles={['institute_admin']}>
              <InstituteAdminLayout />
            </ProtectedRoute>
          }
        >
          <Route index element={<Navigate to="/org-admin/home" replace />} />
          <Route path="home" element={<InstituteAdminDashboard />} />
          <Route path="academic-setup" element={<AcademicSetup />} />
          <Route path="users" element={<InstituteAdminManageUsers />} />
          {/* Legacy paths — redirect to the merged Manage Users screen. */}
          <Route path="teachers" element={<Navigate to="/org-admin/users" replace />} />
          <Route path="students" element={<Navigate to="/org-admin/users?tab=students" replace />} />
          <Route path="batches" element={<InstituteAdminBatches />} />
          <Route path="batches/:batchId" element={<BatchDetail />} />
          <Route path="course-progress" element={<InstituteAdminCourseProgress />} />
          <Route path="reporting" element={<AdminReporting />} />
          <Route path="content" element={<InstituteAdminContent />} />
          <Route path="content/new" element={<InstituteAdminCourseBuilder />} />
          <Route path="content/:courseId" element={<InstituteAdminCourseBuilder />} />
          <Route path="notifications" element={<Navigate to="/org-admin/home" replace />} />
          <Route path="audit-logs" element={<AuditLogs />} />
          <Route path="profile" element={<Profile />} />
          <Route path="account-settings" element={<AccountSettings />} />
          <Route path="change-password" element={<ChangePassword />} />
        </Route>

        <Route
          path="/trainer"
          element={
            <ProtectedRoute allowedRoles={['trainer']}>
              <InstructorLayout />
            </ProtectedRoute>
          }
        >
          <Route index element={<Navigate to="/trainer/home" replace />} />
          <Route path="home" element={<InstructorHome />} />
          <Route path="courses" element={<InstructorAssignedCourses />} />
          <Route path="courses/:courseId" element={<CourseDetail />} />
          <Route path="courses/:courseId/create-task" element={<CreateTask />} />
          <Route path="learners" element={<InstructorLearnerProgress />} />
          <Route path="engage" element={<Engage mode="trainer" />} />
          <Route path="reports" element={<InstructorReports />} />
          <Route path="assessments" element={<InstructorAssessments />} />
          <Route path="notifications" element={<Navigate to="/trainer/home" replace />} />
          <Route path="profile" element={<Profile />} />
          <Route path="change-password" element={<ChangePassword />} />
          <Route path="interns" element={<InstructorStudents />} />
          <Route path="projects" element={<Navigate to="/trainer/courses" replace />} />
          <Route path="projects/:courseId" element={<CourseDetail />} />
          <Route path="projects/:courseId/create-task" element={<CreateTask />} />
          <Route path="submissions" element={<Navigate to="/trainer/home" replace />} />
        </Route>

        <Route
          path="/student"
          element={
            <ProtectedRoute allowedRoles={['student']}>
              <StudentLayout />
            </ProtectedRoute>
          }
        >
          <Route index element={<Navigate to="/student/home" replace />} />
          <Route path="home" element={<StudentHome />} />
          <Route path="my-courses" element={<StudentMyCourses />} />
          <Route path="my-courses/:courseId" element={<StudentMyCourses />} />
          <Route path="progress" element={<StudentProgress />} />
          <Route path="engage" element={<Engage mode="student" />} />
          <Route path="notifications" element={<Navigate to="/student/home" replace />} />
          <Route path="profile" element={<Profile />} />
          <Route path="change-password" element={<ChangePassword />} />
        </Route>

        <Route path="/" element={<Navigate to="/login" replace />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
      </Suspense>
      </div>
      </div>
    </BrowserRouter>
    </TenantProvider>
  )
}

export default App
