import { fromHex, toB64u } from "./encoding.ts";

const MAX_AGE_MS = 5 * 60_000;
const MAX_SKEW_MS = 60_000;

/** Google's `tokenPayloadExternal`, limited to what is read here. Any field may be absent. */
export interface TokenPayload {
  requestDetails?: {
    requestHash?: string;
    timestampMillis?: string;
    requestPackageName?: string;
  };
  appIntegrity?: {
    appRecognitionVerdict?: string;
    packageName?: string;
    certificateSha256Digest?: string[];
    versionCode?: string;
  };
  deviceIntegrity?: {
    deviceRecognitionVerdict?: string[];
    deviceAttributes?: { sdkVersion?: number };
    recentDeviceActivity?: { deviceActivityLevel?: string };
  };
  accountDetails?: { appLicensingVerdict?: string };
}

export interface Expected {
  requestHash: string;
  packageName: string;
  /** `PLAY_CERT_SHA256`: hex digests, colons optional, comma separated. */
  certSha256: string;
  /** Unix seconds. */
  now: number;
}

export type Reason = "hash" | "stale" | "package" | "app" | "cert" | "device";

export type Verdict = { ok: true; vc: number | undefined } | { ok: false; reason: Reason };

function allowedDigests(config: string): Set<string> {
  const digests = config
    .split(",")
    .map((entry) => entry.trim().replaceAll(":", ""))
    .filter((hex) => /^[0-9a-fA-F]{64}$/.test(hex))
    .map((hex) => toB64u(fromHex(hex)));
  return new Set(digests);
}

function deviceLabels(payload: TokenPayload): string[] {
  const labels = payload.deviceIntegrity?.deviceRecognitionVerdict;
  return Array.isArray(labels) ? labels : [];
}

export function accept(payload: TokenPayload, expected: Expected): Verdict {
  const request = payload.requestDetails;
  const app = payload.appIntegrity;

  if (request?.requestHash !== expected.requestHash) return { ok: false, reason: "hash" };

  const age = expected.now * 1000 - Number(request.timestampMillis);
  // Written as a negation so that a missing timestamp (NaN) is rejected too.
  if (!(age <= MAX_AGE_MS && age >= -MAX_SKEW_MS)) return { ok: false, reason: "stale" };

  if (request.requestPackageName !== expected.packageName || app?.packageName !== expected.packageName) {
    return { ok: false, reason: "package" };
  }
  if (app.appRecognitionVerdict !== "PLAY_RECOGNIZED") return { ok: false, reason: "app" };

  const allowed = allowedDigests(expected.certSha256);
  const digests = Array.isArray(app.certificateSha256Digest) ? app.certificateSha256Digest : [];
  if (!digests.some((digest) => allowed.has(digest.replace(/=+$/, "")))) return { ok: false, reason: "cert" };

  if (!deviceLabels(payload).includes("MEETS_DEVICE_INTEGRITY")) return { ok: false, reason: "device" };

  const versionCode = Number(app.versionCode);
  return { ok: true, vc: Number.isInteger(versionCode) ? versionCode : undefined };
}

/** For logging only, never for the decision. */
export function signals(payload: TokenPayload) {
  const device = payload.deviceIntegrity;
  return {
    strong: deviceLabels(payload).includes("MEETS_STRONG_INTEGRITY") ? 1 : 0,
    sdk: device?.deviceAttributes?.sdkVersion ?? "na",
    act: device?.recentDeviceActivity?.deviceActivityLevel ?? "na",
    lic: payload.accountDetails?.appLicensingVerdict ?? "na",
  };
}
