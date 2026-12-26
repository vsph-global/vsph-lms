# Product

<!-- impeccable:product-schema 1 -->

**VSPH LMS — product brief**  
Confirmed product direction: 25 December 2026. This document describes the product and its users. `DESIGN.md` is the authoritative VSPH visual design system; this document does not replace it.

## Platform

web

The root Impeccable context refers to the existing web application. The product itself has two equally important delivery surfaces: the responsive web application and the Flutter mobile application for Android and iOS. Mobile is not an afterthought. The current native app is learner-focused; expanding native administrative or trainer capabilities is an open decision, not an existing promise.

## Users

VSPH LMS is a reusable client-product foundation for educational institutions, training providers, and companies that deliver structured learning. The intended customer is an organization commissioning or adapting an LMS, not exclusively VSPH's own training team.

The client application has four principal role contexts:

| User | Situation and job to be done |
|---|---|
| Platform super admin | Operates an installation serving one or more organizations; manages the platform's organizations, users, and audit activity. |
| Organization administrator | Onboards and manages staff and learners, organizes batches and enrollments, builds or publishes courses, and monitors training outcomes for their organization. |
| Trainer / teacher | Delivers assigned courses, reviews coursework, provides useful feedback, manages discussions, and follows learners' progress. |
| Student / learner | Signs into the assigned organization, finds their courses, follows a learning roadmap, submits work, receives feedback, and earns completion credentials when requirements are met. |

A person may hold several roles or memberships; their permitted actions and organization context must be resolved from their actual membership and role. Do not make the user choose a role to authenticate if this is already determined by their account. Public self-service registration is not an assumed requirement; invited-account and password-recovery flows are established.

VSPH's own engineers and delivery staff are a distinct future audience for an internal LMS provisioning tool. They are not customers or learner-portal users merely because their organization develops the product.

## Product Purpose

Deliver a working, reliable, customizable learning management system foundation that can be reused when a client requests an LMS. VSPH should be able to start from established course delivery, user management, enrollment, assessment, reporting, and mobile functionality instead of rebuilding common infrastructure for each engagement.

**Learning and management have equal importance.** A capable administration portal is not a substitute for a good learning experience, and an appealing learner interface is not a substitute for dependable administration. Trainers, learners, and administrators should all be able to complete real tasks from beginning to end.

Success means that:

- A client-specific LMS can be presented, evaluated, and adapted without a from-scratch development effort.
- Administrators can reliably manage their authorized organization, cohorts, course content, access and reporting.
- Learners can navigate, learn, submit work, understand progress and earn valid credentials on supported devices.
- Trainers can review and assess work without avoidable friction, losing state, or reasoning from misleading metrics.
- The reusable foundation stays coherent across client variations and can be verified using representative synthetic data.

Reducing delivery time is a product goal, not a measured performance claim. Although the project may be described as a prototype or starting point for client projects, core demonstrated workflows must actually work; do not substitute mock data, inert controls or incomplete behavior simply to make a demonstration look finished.

## Positioning

VSPH LMS is a **reusable, white-label-capable LMS foundation** for education and training deployments, not a generic CRM, a public consumer course marketplace, or a single organization's bespoke dashboard.

Its intended advantage is delivery reuse: shared product workflows, a reusable codebase, an established brand/design foundation, and configurable client requirements. Client-specific modifications may be necessary, but recurring customization should progressively become repeatable configuration instead of manual duplication.

The longer-term direction is an internal **white-label provisioning platform** that generates configured client repositories from a known version of the LMS foundation. This is a planned capability, not a feature that exists today.

## Operating Context

### Client LMS

The existing project is a modular monolith. The web frontend lives in `frontend/` (React, TypeScript and Vite); the learner mobile app lives in `student_mobile_app/` (Flutter for Android and iOS). Both use the same Django REST Framework API. PostgreSQL stores domain records, Redis and Celery support background processing, and JWT establishes identity. Role- and organization-level authorization remains a separate requirement.

Representative workflow:

1. An authorized administrator creates or configures the organization, adds trainers and learners, and sets up courses and batches.
2. Learners are enrolled in applicable courses through their organization memberships.
3. Learners work through content, tasks and quizzes; existing prerequisites and completion requirements govern their progress.
4. Trainers evaluate applicable submissions and provide feedback.
5. Progress, rewards, certificates, and reports reflect completed work and correct membership scope.

Administrative and learner workflows should remain usable on the supported platforms and device sizes. Web and mobile development should be planned with equal importance, while respecting the current platform-specific capabilities. Do not claim that mobile includes all web administration functions when that functionality has not been implemented or verified.

The local development environment uses Docker Compose with the database, cache/broker, API, background worker, and web frontend. The mobile app is a separate Flutter client. A local configuration uses synthetic data and development-only credentials; production services, real client data and operational readiness are independent concerns.

### Future internal VSPH provisioning platform

The internal provisioning dashboard is a control plane for VSPH's own delivery staff. It is separate from the LMS super-admin portal and must not be available in generated client-facing applications.

The planned workflow is to select a template version, enter a client specification, validate the choices, preview the proposed configuration, and generate a new client repository that contains the configured LMS. Example specification inputs:

- Organization or client name and approved branding assets, including logo, accessible color choices and product identity.
- Required single-organization or multi-organization tenancy model and applicable organization structure.
- Required user roles (such as super admin, organization admin, trainer and learner) and corresponding permissions.
- Required modules and features, along with their dependencies and supported configuration options.
- Client-specific requirements that may require deliberate implementation work rather than a simple configuration toggle.

The output is an independently usable, ready-to-run client LMS repository derived from the chosen foundation, with the selected settings, branding and feature configuration, appropriate documentation, and no VSPH internal provisioning dashboard, generator-only code, credentials or unrelated client materials. A client-specific application retains the functional client portals it needs; the internal control plane is never confused with the customer's super-admin function.

The initial scope stops at **repository generation**. It does not include hosting purchases, automatic database or infrastructure provisioning in a real environment, automatic production deployment, or ongoing operation of client installations. Later automation may be considered separately. No implementation of this provisioning capability is implied by the product brief.

The desired generation behavior is transparent, reproducible and safe to validate: equivalent specifications should yield consistent configuration from a pinned source version, incompatible choices should be reported rather than silently changed, and secrets should be supplied separately from generated source. The exact generator architecture, repository ownership/naming, feature-toggle mechanism, and how downstream clients receive future core updates remain open.

## Capabilities and Constraints

### Existing foundation (source-verified)

- Email/password authentication, invites, password reset, token refresh, organization membership and role handling.
- Organization, staff, learner, and cohort/batch management; roster import and enrollment.
- Course authoring and publication; modules, chapters, nodes, learning materials, prerequisites, quizzes, tasks and legacy assignment workflows.
- Trainer evaluation, grading and written feedback, course discussions, and learner progress reporting.
- Points/rewards, certificate templates and certificate issuance, download and verification.
- Organization and cohort analytics, platform overview and audit functionality.
- Responsive web application and a learner-focused Flutter app sharing the backend.

These capabilities are present in the source; their deployed availability, production scale and the native app's full device-level behavior must be verified independently. The repository contains inherited descriptions and branding from the foundation; do not treat every README edition or roadmap item as an implemented VSPH feature.

### Boundaries

- Keep client data isolated by organization and apply authorization to affected resources, not just to authentication identity.
- Workflow correctness is non-negotiable: accepted coursework must be recoverable, completion requires all applicable work, credentials and rewards must not be awarded prematurely or duplicated, and reports must truthfully distinguish zero from unknown.
- Preserve the modular monolith and existing technology choices unless a concrete requirement justifies an architectural change. Prefer simple, maintainable solutions to unnecessary services or abstractions.
- Allow client-specific customization without weakening security, functional correctness, API contracts, or cross-platform consistency.
- Do not fabricate customers, results, pricing, credentials, testimonials, integrations, support promises, or deployed functionality.
- The internal provisioning platform is future work. Do not add it as a hidden part of a client instance or build it incidentally while polishing existing screens.

## Brand Commitments

The reusable baseline application is named **VSPH LMS**. Use the existing VSPH identity and approved logo/mark assets; the public browser title and application identity should not retain obsolete TutorLoom branding. Preserve upstream source attribution, notices, and applicable licenses.

`DESIGN.md` defines the baseline visual system. Use it for UI work rather than adding visual-world or component recipes to PRODUCT.md. Client-specific branding is a planned customization point, not permission to replace the approved VSPH identity arbitrarily in the reusable baseline.

Product language should be direct, professional and understandable to nontechnical administrators, trainers and learners. Prefer accurate role, organization and learning terminology over developer jargon or promotional claims.

## Evidence on Hand

- `README.md`: foundation description, architecture, screenshots, local run instructions and edition information. Cross-check with actual implementation before relying on inherited claims.
- `DESIGN.md`: original VSPH visual system, including brand colors, typography and component guidance.
- `frontend/public/branding/vsph-logo.svg` and `vsph-mark.svg`: existing approved VSPH vector assets reused from the Leads project.
- `frontend/`, `student_mobile_app/` and the Django app packages: actual implementation evidence and route/role behavior.
- `.agents/skills-catalog.md`: available project skills. Use the relevant skill for the task rather than enabling every skill at once; inspect third-party scripts before running.
- Existing isolated local demo data and backend/frontend tests can establish role access and selected workflows. Synthetic demonstration data is not evidence of real customers or actual production adoption.

No confirmed client pricing, real customer case studies, production deployment guarantees, or measured reduction in delivery time have been supplied.

## Product Principles

1. **Learning and management, equally.** Protect the learner's ability to learn and the organization's ability to administer training. Design neither at the other's expense.
2. **Reuse before reinvention.** Build a durable LMS foundation; convert recurring client customization into repeatable mechanisms when justified.
3. **Correctness before expansion.** Prioritize authorization, data integrity, reliable grading and completion, accessibility, truthful metrics, and regression tests over superficial feature expansion.
4. **Web and mobile both matter.** Plan changes with both delivery surfaces in mind. Preserve a coherent product experience while recognizing platform-specific workflows and actual capabilities.
5. **Separate the internal control plane.** The eventual generator serves VSPH; the generated repository serves the client. Keep internal tools, credentials and unrelated client material out of deliverables.

## Accessibility & Inclusion

The product serves learners and staff on a range of devices, input methods and screen sizes. Keep forms, navigation, course sequences and assessment workflows understandable and operable with visible keyboard focus, meaningful labels, readable contrast, appropriate touch targets, and truthful feedback. Avoid motion or decoration that obstructs essential work. Accessibility should be verified in the actual rendered experience; the product must not claim certification or compliance without evidence.
