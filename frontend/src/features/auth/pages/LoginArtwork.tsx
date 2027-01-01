// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import styles from "./LoginArtwork.module.css";

export default function LoginArtwork() {
  return (
    <div className={styles.artwork} aria-hidden="true">
      <img
        src={`${import.meta.env.BASE_URL}branding/lms-login-artwork.webp`}
        alt=""
        width={800}
        height={380}
        decoding="async"
        draggable={false}
      />
    </div>
  );
}
