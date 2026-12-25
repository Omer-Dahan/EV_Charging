import assert from "node:assert/strict";
import { test } from "node:test";
import { accept, signals, type Expected, type TokenPayload } from "../src/verdict.ts";

const NOW = 1_800_000_000;
// 32 bytes 0xfb, spelled as Play Console shows it and as Google sends it.
const CERT_HEX = Array(32).fill("FB").join(":");
const CERT_B64U = Buffer.alloc(32, 0xfb).toString("base64url");

const expected: Expected = {
  requestHash: "expected-hash",
  packageName: "com.example.app",
  certSha256: CERT_HEX,
  now: NOW,
};

function payload(change: (p: Required<TokenPayload>) => void = () => {}): TokenPayload {
  const p: Required<TokenPayload> = {
    requestDetails: {
      requestHash: "expected-hash",
      timestampMillis: String(NOW * 1000),
      requestPackageName: "com.example.app",
    },
    appIntegrity: {
      appRecognitionVerdict: "PLAY_RECOGNIZED",
      packageName: "com.example.app",
      certificateSha256Digest: [CERT_B64U],
      versionCode: "42",
    },
    deviceIntegrity: { deviceRecognitionVerdict: ["MEETS_DEVICE_INTEGRITY"] },
    accountDetails: { appLicensingVerdict: "LICENSED" },
  };
  change(p);
  return p;
}

const rejects = (reason: string, input: TokenPayload, want: Expected = expected) =>
  assert.deepEqual(accept(input, want), { ok: false, reason });

const passes = (input: TokenPayload, want: Expected = expected) =>
  assert.deepEqual(accept(input, want), { ok: true, vc: 42 });

test("a good verdict passes, without STRONG", () => passes(payload()));

test("hash", () => {
  rejects("hash", payload((p) => (p.requestDetails.requestHash = "other")));
  rejects("hash", {});
});

test("stale", () => {
  const at = (offsetMs: number) => payload((p) => (p.requestDetails.timestampMillis = String(NOW * 1000 + offsetMs)));
  passes(at(-300_000));
  passes(at(60_000));
  rejects("stale", at(-300_001));
  rejects("stale", at(60_001));
  rejects("stale", payload((p) => delete p.requestDetails.timestampMillis));
});

test("package", () => {
  rejects("package", payload((p) => (p.requestDetails.requestPackageName = "com.other")));
  rejects("package", payload((p) => (p.appIntegrity.packageName = "com.other")));
  rejects("package", payload((p) => delete (p as TokenPayload).appIntegrity));
});

test("app", () => {
  rejects("app", payload((p) => (p.appIntegrity.appRecognitionVerdict = "UNRECOGNIZED_VERSION")));
});

test("cert", () => {
  const other = Buffer.alloc(32, 1).toString("base64url");
  rejects("cert", payload((p) => (p.appIntegrity.certificateSha256Digest = [other])));
  rejects("cert", payload((p) => delete p.appIntegrity.certificateSha256Digest));
  rejects("cert", payload(), { ...expected, certSha256: "" });
});

test("a hex certificate with colons matches a base64url digest, padded or not, in a list", () => {
  passes(payload((p) => (p.appIntegrity.certificateSha256Digest = [`${CERT_B64U}=`])));
  passes(payload(), { ...expected, certSha256: `${"00".repeat(32)}, ${CERT_HEX.toLowerCase()}` });
});

test("device", () => {
  rejects("device", payload((p) => delete p.deviceIntegrity.deviceRecognitionVerdict));
  rejects("device", payload((p) => (p.deviceIntegrity.deviceRecognitionVerdict = ["MEETS_BASIC_INTEGRITY"])));
});

test("licensing never blocks", () => {
  passes(payload((p) => (p.accountDetails.appLicensingVerdict = "UNLICENSED")));
});

test("signals", () => {
  assert.deepEqual(signals({}), { strong: 0, sdk: "na", act: "na", lic: "na" });
  const full = payload((p) => {
    p.deviceIntegrity = {
      deviceRecognitionVerdict: ["MEETS_DEVICE_INTEGRITY", "MEETS_STRONG_INTEGRITY"],
      deviceAttributes: { sdkVersion: 34 },
      recentDeviceActivity: { deviceActivityLevel: "LEVEL_1" },
    };
  });
  assert.deepEqual(signals(full), { strong: 1, sdk: 34, act: "LEVEL_1", lic: "LICENSED" });
});
