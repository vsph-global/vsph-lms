// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  Eye,
  EyeOff,
  ShieldCheck,
  Building2,
  GraduationCap,
  BookOpen,
  ArrowLeft,
  Loader2,
} from "lucide-react";
import BrandLogo, { APP_NAME } from "@/components/ui/BrandLogo";
import { useTenant } from "@/context/TenantContext";
import {
  setStoredOrganizations,
  setStoredUser,
  setStoredToken,
  setStoredRefreshToken,
} from "@/lib/auth";
import { ROLE_PATHS } from "@/lib/constants";
import { clearActAs } from "@/lib/actAs";
import { isValidEmail } from "@/lib/validation";
import { appendLoginAudit } from "@/lib/auditLog";
import { loginApi } from "@/lib/api/auth";
import { mapBackendRolesToAppRoles, collectRawRoles } from "@/lib/roleMapping";
import type { UserRole, StoredOrganization } from "@/lib/auth";
import { resolveOrgLogoUrl } from "@/lib/tenantUtils";
import Modal from "@/components/ui/Modal";
import ChoiceCard from "@/components/ui/ChoiceCard";
import styles from "./Login.module.css";
import LoginArtwork from "./LoginArtwork";

// Key by source at each call site: a failed image stays replaced until its
// URL changes, and returning to a previously failed URL can retry it.
function LoginImage({ src, fallback, className }: Readonly<{
  src: string | null;
  fallback: React.ReactNode;
  className: string;
}>) {
  const [failed, setFailed] = useState(false);

  if (!src || failed) return fallback;

  return (
    <img
      src={src}
      alt=""
      draggable={false}
      onDragStart={(event) => event.preventDefault()}
      onError={() => setFailed(true)}
      className={`${className} select-none [-webkit-user-drag:none]`}
    />
  );
}

export default function Login() {
  const { tenant } = useTenant();
  const orgName = tenant?.name?.trim() || APP_NAME;
  const tenantLogoUrl = tenant?.logo_url?.trim() || null;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<{
    email?: string;
    password?: string;
  }>({});
  const [formError, setFormError] = useState("");
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const invalidFocus = useRef<"email" | "password" | null>(null);
  const submissionPending = useRef(false);
  const [roleChoice, setRoleChoice] = useState<null | {
    id: string;
    email: string;
    name: string;
    orgs: StoredOrganization[];
    availableRoles: UserRole[];
    defaultRole: UserRole;
  }>(null);
  // Which step of the "Continue as" flow is showing: pick a role, then (if the
  // user belongs to more than one org) pick which organization to enter.
  const [step, setStep] = useState<"role" | "org">("role");
  const [selectedRole, setSelectedRole] = useState<UserRole | null>(null);
  const stepHeadingRef = useRef<HTMLHeadingElement>(null);
  const previousStep = useRef<"role" | "org" | null>(null);

  const trimmedEmail = email.trim();

  // Focus after the error descriptions have entered the DOM.
  useEffect(() => {
    if (invalidFocus.current === null) return;
    const field = invalidFocus.current === "email" ? emailRef : passwordRef;
    invalidFocus.current = null;
    field.current?.focus();
  }, [fieldErrors]);

  // The dialog stays mounted when choosing a role opens organization selection.
  // Restore meaningful focus when the previously focused choice disappears.
  useEffect(() => {
    if (roleChoice && previousStep.current !== null && previousStep.current !== step) {
      stepHeadingRef.current?.focus();
    }
    previousStep.current = roleChoice ? step : null;
  }, [roleChoice, step]);

  // Commit the chosen role (and, when relevant, the chosen org) and enter the app.
  const finalizeLogin = (role: UserRole, org?: StoredOrganization) => {
    if (!roleChoice) return;
    clearActAs();
    setStoredUser({
      id: roleChoice.id,
      email: roleChoice.email,
      name: roleChoice.name,
      role,
      roles: roleChoice.availableRoles, // preserve ALL roles
    });
    // The whole app resolves the active org as getStoredOrganizations()[0], so
    // move the picked org to the front while keeping the others available.
    if (org) {
      setStoredOrganizations([
        org,
        ...roleChoice.orgs.filter((o) => o.id !== org.id),
      ]);
    }
    appendLoginAudit(roleChoice.email, true);
    setRoleChoice(null);
    setStep("role");
    setSelectedRole(null);
    const basePath = ROLE_PATHS[role] || "/student";
    window.location.replace(`/lms${basePath}/home`);
  };

  // Opens the "Continue as" modal when the user needs to disambiguate a role
  // and/or an org. Returns true if a choice is required (modal opened), false
  // when the caller should navigate immediately.
  const beginContinueFlow = (choice: {
    id: string;
    email: string;
    name: string;
    orgs: StoredOrganization[];
    availableRoles: UserRole[];
    defaultRole: UserRole;
  }): boolean => {
    if (choice.availableRoles.length > 1) {
      setSelectedRole(null);
      setStep("role");
      setRoleChoice(choice);
      return true;
    }
    if (choice.orgs.length > 1 && choice.defaultRole !== "superadmin") {
      setSelectedRole(choice.defaultRole);
      setStep("org");
      setRoleChoice(choice);
      return true;
    }
    return false;
  };

  // A role was picked — go on to org selection if that role spans multiple orgs.
  const handlePickRole = (role: UserRole) => {
    if (!roleChoice) return;
    if (roleChoice.orgs.length > 1 && role !== "superadmin") {
      setSelectedRole(role);
      setStep("org");
      return;
    }
    finalizeLogin(role, role === "superadmin" ? undefined : roleChoice.orgs[0]);
  };

  const handlePickOrg = (org: StoredOrganization) => {
    if (!roleChoice || !selectedRole) return;
    finalizeLogin(selectedRole, org);
  };

  // Dismissing the modal falls back to sensible defaults so the user still lands
  // somewhere rather than being stuck on the login screen.
  const handleDismissContinue = () => {
    if (!roleChoice) return;
    if (step === "org" && selectedRole)
      finalizeLogin(selectedRole, roleChoice.orgs[0]);
    else finalizeLogin(roleChoice.defaultRole, roleChoice.orgs[0]);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submissionPending.current) return;

    const errors: typeof fieldErrors = {};
    if (!trimmedEmail) errors.email = "Enter your email address.";
    else if (!isValidEmail(trimmedEmail) || emailRef.current?.validity.typeMismatch) errors.email = "Enter a valid email address.";
    if (!password.trim()) errors.password = "Enter your password.";
    setFormError("");
    invalidFocus.current = errors.email ? "email" : errors.password ? "password" : null;
    setFieldErrors(errors);
    if (errors.email || errors.password) return;

    submissionPending.current = true;
    setLoading(true);
    try {
      // Call real backend login API
      const res = await loginApi({ email: trimmedEmail, password });

      // Map backend roles (e.g. "superadmin") to frontend roles/paths. Roles may
      // arrive top-level and/or inside each organization membership, so union both.
      const { roles: availableRoles, defaultRole } = mapBackendRolesToAppRoles(
        collectRawRoles(res.user),
      );

      const orgs: StoredOrganization[] = (res.user.organizations ?? []).map(
        (o) => ({
          id: Number(o.org_id ?? o.id),
          name: o.name,
          role: o.role,
          logo: o.logo,
          primary_color: o.primary_color,
          accent_color: o.accent_color,
        }),
      );

      // Save token + organizations now, role selection later
      setStoredOrganizations(orgs);

      const userId = res.user.id || res.user.uuid || res.user.user_id;

      setStoredUser({
        id: userId,
        email: res.user.email,
        name:
          `${res.user.first_name || ""} ${res.user.last_name || ""}`.trim() ||
          res.user.username,
        role: defaultRole,
        roles: availableRoles, // preserve ALL roles from backend
      });
      setStoredToken(res.access);
      setStoredRefreshToken(res.refresh);

      // Ask the user to disambiguate when they have multiple roles and/or belong
      // to more than one org. Otherwise keep default behavior and navigate now.
      if (
        beginContinueFlow({
          id: userId || "",
          email: res.user.email,
          name:
            `${res.user.first_name || ""} ${res.user.last_name || ""}`.trim() ||
            res.user.username,
          orgs,
          availableRoles,
          defaultRole,
        })
      ) {
        return;
      }

      appendLoginAudit(trimmedEmail, true);
      const basePath = ROLE_PATHS[defaultRole] || "/student";
      window.location.replace(`/lms${basePath}/home`);
    } catch (err) {
      setFormError(err instanceof Error && err.message ? err.message : "Login failed. Please try again.");
    } finally {
      submissionPending.current = false;
      setLoading(false);
    }
  };

  const roleLabel = (r: string): string => {
    if (r === "superadmin") return "Super Admin";
    if (r === "institute_admin") return "Organization Admin";
    if (r === "trainer") return "Trainer";
    return "Student";
  };

  return (
    <main className={styles.page}>
      <div className={styles.composition}>
        <div className={`${styles.panel} ${styles.artwork}`}>
          <LoginArtwork />
          <p className={styles.artIdentity}>{orgName}</p>
        </div>
        <div className={`${styles.panel} ${styles.formPane}`}>
          <div className={styles.formContent}>
            <div className="flex flex-col items-start mb-5 select-none">
              <LoginImage
                key={tenantLogoUrl ?? ""}
                src={tenantLogoUrl}
                className="h-10 max-w-full object-contain"
                fallback={<BrandLogo size="md" className={styles.brandLogo} />}
              />
            </div>
            <div className="mb-2">
              <h1 id="login-title" className={`${styles.title} font-bold text-vsph-navy`}>
                Welcome Back!
              </h1>
              <p className="mt-2 text-[15px] leading-relaxed text-vsph-navy/70">
                Sign in to your learning workspace.
              </p>
            </div>

            <form noValidate onSubmit={handleSubmit} aria-labelledby="login-title" className={styles.form}>
              <div className="grid gap-1.5">
                <label
                  htmlFor="email"
                  className={`${styles.fieldLabel} text-sm font-medium text-vsph-navy/80`}
                >
                  Email
                </label>
                <input
                  ref={emailRef}
                  id="email"
                  name="email"
                  type="email"
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    if (fieldErrors.email) setFieldErrors((previous) => ({ ...previous, email: undefined }));
                    if (formError) setFormError("");
                  }}
                  placeholder="name@example.com"
                  className={`${styles.input} w-full min-h-12 rounded-lg bg-white px-3.5 py-2.5 text-base text-vsph-navy placeholder:text-vsph-navy/70`}
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  required
                  aria-invalid={fieldErrors.email ? true : undefined}
                  aria-describedby={fieldErrors.email ? "login-email-error" : undefined}
                />
                <p id="login-email-error" className={styles.fieldError} aria-live="polite">{fieldErrors.email}</p>
              </div>
              <div className={styles.passwordField}>
                <label
                  htmlFor="password"
                  className={`${styles.fieldLabel} text-sm font-medium text-vsph-navy/80`}
                >
                  Password
                </label>
                <div className={`${styles.passwordInput} relative`}>
                  <input
                    ref={passwordRef}
                    id="password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (fieldErrors.password) setFieldErrors((previous) => ({ ...previous, password: undefined }));
                      if (formError) setFormError("");
                    }}
                    className={`${styles.input} w-full min-h-12 rounded-lg bg-white pl-3.5 pr-13 py-2.5 text-base text-vsph-navy`}
                    autoComplete="current-password"
                    required
                    aria-invalid={fieldErrors.password ? true : undefined}
                    aria-describedby={fieldErrors.password ? "login-password-error" : undefined}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((visible) => !visible)}
                    className="absolute right-0.5 top-1/2 -translate-y-1/2 flex h-11 w-11 items-center justify-center rounded-md text-vsph-navy/70 hover:text-vsph-navy"
                    aria-label="Show password"
                    aria-pressed={showPassword}
                    aria-controls="password"
                    title={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? (
                      <EyeOff className="h-5 w-5" aria-hidden="true" />
                    ) : (
                      <Eye className="h-5 w-5" aria-hidden="true" />
                    )}
                  </button>
                </div>
                <Link
                  to="/forgot-password"
                  className={`${styles.recoveryLink} inline-flex rounded-sm text-right text-sm font-medium text-vsph-core-blue underline underline-offset-2 hover:text-vsph-navy`}
                >
                  Forgot password?
                </Link>
                <p id="login-password-error" className={`${styles.fieldError} ${styles.passwordError}`} aria-live="polite">{fieldErrors.password}</p>
              </div>

              <div className={styles.submitGroup}>
                <div className={styles.formError} role="alert">{formError}</div>
                <button
                  type="submit"
                  aria-disabled={loading || undefined}
                  aria-busy={loading || undefined}
                  className={`${styles.submitButton} inline-flex w-full min-h-12 items-center justify-center gap-2 rounded-lg bg-vsph-navy px-4 py-2.5 text-sm font-semibold text-white`}
                >
                  {loading ? (
                    <>
                      <Loader2 className="h-4 w-4 motion-safe:animate-spin" aria-hidden="true" />
                      Signing in
                    </>
                  ) : (
                    "Sign in"
                  )}
                </button>
                <div role="status" className="sr-only">{loading ? "Signing in. Please wait." : ""}</div>
              </div>
            </form>
          </div>
        </div>
      </div>

      {/* "Continue as" — pick a role, then (for multi-org users) an organization */}
      <Modal
        open={!!roleChoice}
        onClose={handleDismissContinue}
        maxWidth="max-w-sm"
        ariaLabelledBy="login-workspace-heading"
        ariaDescribedBy="login-workspace-description"
        className={styles.roleDialog}
      >
        {roleChoice ? (
          <div>
            {/* Header */}
            <div className="text-center mb-6">
              <div className="inline-flex items-center justify-center h-12 w-12 rounded-md bg-vsph-navy mb-3">
                {step === "org" ? (
                  <Building2 className="h-6 w-6 text-white" />
                ) : (
                  <ShieldCheck className="h-6 w-6 text-white" />
                )}
              </div>
              <h2 ref={stepHeadingRef} tabIndex={-1} id="login-workspace-heading" className="text-lg font-bold text-vsph-navy">
                {step === "org" ? "Select organization" : "Continue as"}
              </h2>
              <p id="login-workspace-description" className="text-sm text-vsph-navy/70 mt-1">
                {step === "org" ? (
                  "Choose which organization you want to enter."
                ) : (
                  <>
                    Hi{" "}
                    <span className="font-semibold text-vsph-navy">
                      {roleChoice.name}
                    </span>
                    ! Pick a workspace to enter.
                  </>
                )}
              </p>
            </div>

            {step === "role" ? (
              /* Role cards */
              <div className="space-y-2.5">
                {roleChoice.availableRoles.map((r) => {
                  const meta: Record<
                    string,
                    {
                      icon: React.ReactNode;
                      color: string;
                      bg: string;
                      border: string;
                      desc: string;
                    }
                  > = {
                    superadmin: {
                      icon: <ShieldCheck className="h-5 w-5" />,
                      color: "text-indigo-700",
                      bg: "bg-indigo-50",
                      border: "border-indigo-200",
                      desc: "Manage organizations across the platform",
                    },
                    institute_admin: {
                      icon: <Building2 className="h-5 w-5" />,
                      color: "text-vsph-core-blue",
                      bg: "bg-vsph-core-blue/5",
                      border: "border-vsph-core-blue/30",
                      desc: "Manage your organization, staff & courses",
                    },
                    trainer: {
                      icon: <BookOpen className="h-5 w-5" />,
                      color: "text-amber-800",
                      bg: "bg-amber-50",
                      border: "border-amber-200",
                      desc: "Teach courses and track learner progress",
                    },
                    student: {
                      icon: <GraduationCap className="h-5 w-5" />,
                      color: "text-emerald-800",
                      bg: "bg-emerald-50",
                      border: "border-emerald-200",
                      desc: "Access your courses and assessments",
                    },
                  };
                  const m = meta[r] ?? meta.student;
                  return (
                    <ChoiceCard
                      key={r}
                      icon={m.icon}
                      title={roleLabel(r)}
                      description={m.desc}
                      selected={r === roleChoice.defaultRole}
                      color={m.color}
                      bg={m.bg}
                      border={m.border}
                      onClick={() => handlePickRole(r)}
                    />
                  );
                })}
              </div>
            ) : (
              /* Organization cards */
              <div className="space-y-2.5">
                {roleChoice.orgs.map((org, idx) => {
                  const logoUrl = resolveOrgLogoUrl(org.logo);
                  return (
                    <ChoiceCard
                      key={org.id}
                      icon={
                        <LoginImage
                          key={logoUrl ?? ""}
                          src={logoUrl}
                          className="h-full w-full object-contain"
                          fallback={<Building2 className="h-5 w-5" />}
                        />
                      }
                      title={org.name}
                      description={roleLabel(
                        selectedRole ?? roleChoice.defaultRole,
                      )}
                      selected={idx === 0}
                      onClick={() => handlePickOrg(org)}
                    />
                  );
                })}
                {roleChoice.availableRoles.length > 1 && (
                  <button
                    type="button"
                    onClick={() => setStep("role")}
                    className="mt-1 inline-flex min-h-11 items-center gap-1.5 rounded-sm text-sm font-medium text-vsph-navy/70 transition-colors hover:text-vsph-navy focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-vsph-core-blue"
                  >
                    <ArrowLeft className="h-4 w-4" />
                    Back to roles
                  </button>
                )}
              </div>
            )}
          </div>
        ) : null}
      </Modal>
    </main>
  );
}
