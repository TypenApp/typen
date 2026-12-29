/**
 * Release data for the public site.
 *
 * Everything that describes a downloadable artifact is read from
 * `release-manifest.json` next to this file. Binaries are never committed:
 * `.github/workflows/release.yml` builds every platform from a `v<version>` tag,
 * attaches the installers to a GitHub Release and commits only the merged
 * manifest here. Each `file` becomes a link into that release, so the site
 * cannot advertise a file, size, checksum or platform that was not actually
 * built and published.
 */
import manifest from "./release-manifest.json";

/** The official GitHub organisation and its focused repositories. Typen is MIT-licensed and funded by donations only. */
export const GITHUB_ORG = "TypenApp";
export const GITHUB_ORG_URL = `https://github.com/${GITHUB_ORG}`;
export const GITHUB_REPO = `${GITHUB_ORG}/typen`;
export const GITHUB_REPO_URL = `https://github.com/${GITHUB_REPO}`;
export const GITHUB_LANGUAGE_DATA_REPO = `${GITHUB_ORG}/language-data`;
export const GITHUB_LANGUAGE_DATA_URL = `https://github.com/${GITHUB_LANGUAGE_DATA_REPO}`;
export const GITHUB_MODEL_RESOURCES_REPO = `${GITHUB_ORG}/model-resources`;
export const GITHUB_MODEL_RESOURCES_URL = `https://github.com/${GITHUB_MODEL_RESOURCES_REPO}`;
export const GITHUB_DOCS_REPO = `${GITHUB_ORG}/docs`;
export const GITHUB_DOCS_URL = `https://github.com/${GITHUB_DOCS_REPO}`;
export const LICENSE_NAME = "MIT";
export const LICENSE_URL = `${GITHUB_REPO_URL}/blob/master/LICENSE`;
/** Where donations go. One link, used everywhere a "support" call to action appears. */
export const DONATE_URL = "https://typen.org/donate";

export interface OrgRepositoryInfo {
  name: string;
  slug: string;
  url: string;
  summary: string;
}

export const ORG_REPOSITORIES: OrgRepositoryInfo[] = [
  {
    name: "typen",
    slug: GITHUB_REPO,
    url: GITHUB_REPO_URL,
    summary: "Main desktop application, OS keyboard hooks, Settings UI and public website.",
  },
  {
    name: "language-data",
    slug: GITHUB_LANGUAGE_DATA_REPO,
    url: GITHUB_LANGUAGE_DATA_URL,
    summary: "Global English lexicon pipeline, confusion sets, domain packs and held-out quality corpus.",
  },
  {
    name: "model-resources",
    slug: GITHUB_MODEL_RESOURCES_REPO,
    url: GITHUB_MODEL_RESOURCES_URL,
    summary: "Optional Layer 2 on-device ONNX / GGUF grammar and rewrite model descriptors and signing tools.",
  },
  {
    name: "docs",
    slug: GITHUB_DOCS_REPO,
    url: GITHUB_DOCS_URL,
    summary: "Product guides, architecture specifications and CLI reference.",
  },
];
/**
 * The repository whose GitHub Release hosts the downloadable files. The publish
 * job records it in the manifest (`--download-repo`); by default it is the source repo.
 */
export const DOWNLOAD_REPO: string = (manifest as { download_repo?: string }).download_repo ?? GITHUB_REPO;
export const DOWNLOAD_REPO_URL = `https://github.com/${DOWNLOAD_REPO}`;

type ArtifactKind = "installer" | "portable" | "appimage" | "deb";

type ManifestArtifact = {
  kind: ArtifactKind;
  file: string;
  size_bytes: number;
  sha256: string;
  minisig?: string;
};

type ManifestPack = {
  id: string;
  version: string;
  file: string;
  size_bytes: number;
  sha256: string;
  word_count: number;
  direct_typo_count: number;
};

type ManifestPlatform = {
  built_at: string;
  /** This platform's own version: plain for the stable Windows build, suffixed for betas. */
  full_version: string;
  channel?: string;
  code_signed: boolean;
  notarized?: boolean;
  signature_scheme?: string | null;
  artifacts: ManifestArtifact[];
};

type ReleaseManifest = {
  product: string;
  version: string;
  /** Channel of the GitHub Release the files are attached to (e.g. "beta.4"), not of any one platform. */
  channel: string;
  full_version: string;
  release_tag?: string;
  built_at: string;
  resources: {
    bundle_version: string;
    schema_version: number;
    word_count: number;
    released_at?: string | null;
    artifacts?: Record<string, string>;
  };
  packs: ManifestPack[];
  platforms: Record<string, ManifestPlatform>;
  // Legacy top-level mirror of the win64 entry.
  platform: string;
  code_signed: boolean;
  artifacts: ManifestArtifact[];
};

const RELEASE = manifest as unknown as ReleaseManifest;

/** The product version (1.2.0). The stable Windows build carries exactly this. */
export const APP_VERSION = RELEASE.version;
export const RELEASE_CHANNEL = RELEASE.channel; // e.g. "beta.3"
/** Version string of the GitHub Release the files are published under (1.2.0-beta.3). */
export const FULL_VERSION = RELEASE.full_version;
export const IS_PRERELEASE = RELEASE.channel.toLowerCase() !== "stable";
export const BUILT_AT_ISO = RELEASE.built_at;
/** Git tag of the GitHub Release that holds every platform's files. */
export const RELEASE_TAG = RELEASE.release_tag ?? `v${FULL_VERSION}`;
export const RELEASE_PAGE_URL = `${DOWNLOAD_REPO_URL}/releases/tag/${RELEASE_TAG}`;
export const RELEASES_URL = `${DOWNLOAD_REPO_URL}/releases`;
/** Direct download URL of a file attached to this version's GitHub Release. */
export const releaseAssetUrl = (file: string) =>
  `${DOWNLOAD_REPO_URL}/releases/download/${RELEASE_TAG}/${encodeURIComponent(file)}`;
export const SHA256SUMS_URL = releaseAssetUrl("SHA256SUMS.txt");
/** Windows build signing state (legacy export; prefer `PlatformRelease.codeSigned`). */
export const CODE_SIGNED = RELEASE.platforms.win64?.code_signed ?? RELEASE.code_signed;

export const RESOURCE_BUNDLE_VERSION = RELEASE.resources.bundle_version;
export const BINARY_SCHEMA_VERSION = RELEASE.resources.schema_version;
export const LEXICON_WORD_COUNT = RELEASE.resources.word_count;

/**
 * Ed25519 public root key that the desktop app uses to verify signed
 * resource manifests and release descriptors (updates). Must match
 * `ROOT_PUBLIC_KEY_HEX` in `src/typen/licensing/root_key.py`.
 * The private half lives only on the signing machine.
 */
export const ED25519_PUBLIC_KEY_HEX =
  "aa15967c30afba85bc5381d6c7a4d35adfd9aab7861de52e98214d68fa89e88d";
export const ED25519_KEY_IS_DEV_KEY = false;

export function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${bytes} B`;
}

export interface DownloadArtifact {
  kind: ArtifactKind;
  label: string;
  description: string;
  filename: string;
  url: string;
  sizeBytes: number;
  sizeFormatted: string;
  sha256: string;
  signatureUrl?: string;
}

export type PlatformId = "windows" | "macos" | "linux";

/**
 * Maturity of a platform build, independent of the version's release channel.
 * `stable` builds have been verified end to end on real machines; `beta` builds
 * are feature-complete but have had less real-world mileage; `alpha` builds are
 * built and packaged by CI but not yet tested on a real machine; `coming-soon`
 * builds were not produced for this version.
 */
export type PlatformStatus = "stable" | "beta" | "alpha" | "coming-soon";

export const PLATFORM_STATUS_LABEL: Record<PlatformStatus, string> = {
  stable: "Stable",
  beta: "Beta",
  alpha: "Alpha",
  "coming-soon": "Coming soon",
};

export interface PlatformRelease {
  id: PlatformId;
  osName: string;
  status: PlatformStatus;
  /** What this platform's files are versioned as: "3.0.0" for the stable build, "3.0.0-beta" / "3.0.0-alpha" otherwise. */
  version: string;
  architecture: string;
  requirements: string[];
  artifacts: DownloadArtifact[];
  codeSigned: boolean;
  notarized?: boolean;
  verifyCommand?: string;
  firstRun: string[];
}

const ARTIFACT_LABELS: Record<ArtifactKind, [string, string]> = {
  installer: ["Installer", "Recommended. Shortcuts, optional launch at login, uninstaller."],
  portable: ["Portable", "Unpack anywhere and run. No installer."],
  appimage: ["AppImage", "Single executable; mark it executable and run. No root required."],
  deb: ["Debian / Ubuntu package", "Installs to /opt, registers the IBus engine for Wayland."],
};

function labelFor(a: ManifestArtifact, platform: string): string {
  const base = ARTIFACT_LABELS[a.kind][0];
  const ext = a.file.includes(".") ? a.file.slice(a.file.lastIndexOf(".")) : "";
  if (platform.startsWith("macos") && a.kind === "installer") return "Disk image (.dmg)";
  if (a.kind === "portable" && a.file.endsWith(".tar.gz")) return "Portable (.tar.gz)";
  return `${base} (${ext})`;
}

function toArtifact(a: ManifestArtifact, platform: string): DownloadArtifact {
  return {
    kind: a.kind,
    label: labelFor(a, platform),
    description: ARTIFACT_LABELS[a.kind][1],
    filename: a.file,
    url: releaseAssetUrl(a.file),
    sizeBytes: a.size_bytes,
    sizeFormatted: formatBytes(a.size_bytes),
    sha256: a.sha256,
    signatureUrl: a.minisig ? releaseAssetUrl(a.minisig) : undefined,
  };
}

const KIND_ORDER: ArtifactKind[] = ["installer", "deb", "appimage", "portable"];

function artifactsFor(platforms: string[]): DownloadArtifact[] {
  return platforms
    .flatMap((p) => (RELEASE.platforms[p]?.artifacts ?? []).map((a) => toArtifact(a, p)))
    .sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind));
}

function anySigned(platforms: string[], key: "code_signed" | "notarized"): boolean {
  return platforms.some((p) => Boolean(RELEASE.platforms[p]?.[key]));
}

function versionOf(platforms: string[]): string {
  return platforms.map((p) => RELEASE.platforms[p]?.full_version).find(Boolean) ?? APP_VERSION;
}

const WIN_PLATFORMS = ["win64"];
const MAC_PLATFORMS = ["macos-arm64", "macos-x64"];
const LINUX_PLATFORMS = ["linux-x86_64", "linux-aarch64"];

const windowsArtifacts = artifactsFor(WIN_PLATFORMS);
const macArtifacts = artifactsFor(MAC_PLATFORMS);
const linuxArtifacts = artifactsFor(LINUX_PLATFORMS);
const winSigned = anySigned(WIN_PLATFORMS, "code_signed");
const macSigned = anySigned(MAC_PLATFORMS, "code_signed");
const macNotarized = anySigned(MAC_PLATFORMS, "notarized");

export const PLATFORM_RELEASES: PlatformRelease[] = [
  {
    id: "windows",
    osName: "Windows",
    // Verified end to end on real machines: the Windows build is the stable one.
    status: windowsArtifacts.length ? "stable" : "coming-soon",
    version: versionOf(WIN_PLATFORMS),
    architecture: "Windows 10 / 11, 64-bit",
    requirements: [
      "Windows 10 (1903+) or Windows 11, x64",
      "~300 MB disk space (includes the on-device grammar model and natural-voice runtimes); no Python installation required",
      ...(winSigned ? [] : ["Not code-signed yet — SmartScreen will warn on first run"]),
    ],
    artifacts: windowsArtifacts,
    codeSigned: winSigned,
    verifyCommand: windowsArtifacts[0]
      ? `Get-FileHash .\\${windowsArtifacts[0].filename} -Algorithm SHA256`
      : undefined,
    firstRun: [
      winSigned
        ? "Run the installer; Windows shows the publisher as Omnii."
        : "If SmartScreen appears, choose More info → Run anyway. Compare the SHA-256 under File details and checksum first if you want to be sure.",
      "A tray icon appears. Start typing in any app — corrections apply when you press Space or punctuation.",
      "Right-click the tray icon → Open Settings… to manage your dictionary, variant and profiles.",
    ],
  },
  {
    id: "macos",
    osName: "macOS",
    // Built and packaged by CI, not yet tested on a real Mac.
    status: macArtifacts.length ? "alpha" : "coming-soon",
    version: versionOf(MAC_PLATFORMS),
    architecture: "macOS 12+, Apple Silicon & Intel",
    requirements: [
      "macOS 12 Monterey or later",
      "Input Monitoring and Accessibility permissions (System Settings → Privacy & Security)",
      ...(macNotarized
        ? ["Signed with a Developer ID and notarised by Apple"]
        : macSigned
          ? ["Developer ID signed; notarisation pending"]
          : ["Not notarised yet — right-click → Open on first launch"]),
    ],
    artifacts: macArtifacts,
    codeSigned: macSigned,
    notarized: macNotarized,
    verifyCommand: macArtifacts[0] ? `shasum -a 256 ${macArtifacts[0].filename}` : undefined,
    firstRun: [
      "Open the .dmg and drag Typen to Applications.",
      "On first launch macOS asks for Input Monitoring, then Accessibility. Enable both and relaunch.",
      "A menu-bar icon appears. Corrections apply when you press Space or punctuation.",
    ],
  },
  {
    id: "linux",
    osName: "Linux",
    // Built and packaged by CI, not yet tested on a real Linux machine.
    status: linuxArtifacts.length ? "beta" : "coming-soon",
    version: versionOf(LINUX_PLATFORMS),
    architecture: "x86_64 · X11 sessions, or Wayland via the IBus engine",
    requirements: [
      "X11: an Xorg session with the RECORD and XTEST extensions (default on all major distros)",
      "Wayland: ibus, python3-gi and gir1.2-ibus-1.0; select “English (Typen)” as an input source",
      "Artifacts are minisign-signed; see the .minisig next to each download",
    ],
    artifacts: linuxArtifacts,
    codeSigned: anySigned(LINUX_PLATFORMS, "code_signed"),
    verifyCommand: linuxArtifacts[0] ? `sha256sum ${linuxArtifacts[0].filename}` : undefined,
    firstRun: [
      "Install the .deb (sudo apt install ./typen-desktop_*.deb) or chmod +x the AppImage and run it.",
      "On X11 a tray icon appears and corrections start immediately.",
      "On Wayland open Settings → Keyboard → Input Sources, add “English (Typen)” and switch to it.",
    ],
  },
];

export const AVAILABLE_PLATFORMS = PLATFORM_RELEASES.filter((p) => p.status !== "coming-soon");
export const STABLE_PLATFORMS = PLATFORM_RELEASES.filter((p) => p.status === "stable");
export const BETA_PLATFORMS = PLATFORM_RELEASES.filter((p) => p.status === "beta");
export const ALPHA_PLATFORMS = PLATFORM_RELEASES.filter((p) => p.status === "alpha");
export const UPCOMING_PLATFORMS = PLATFORM_RELEASES.filter((p) => p.status === "coming-soon");

export const WINDOWS_RELEASE = PLATFORM_RELEASES[0];
export const WINDOWS_INSTALLER = WINDOWS_RELEASE.artifacts.find((a) => a.kind === "installer");
export const WINDOWS_PORTABLE = WINDOWS_RELEASE.artifacts.find((a) => a.kind === "portable");

export interface DomainPackRelease {
  id: string;
  name: string;
  version: string;
  wordCount: number;
  directTypoCount: number;
  filename: string;
  downloadUrl: string;
  sizeFormatted: string;
  sha256: string;
}

const PACK_NAMES: Record<string, string> = {
  programming: "Programming",
  medicine: "Medicine",
  finance: "Finance",
  law: "Law",
  business: "Business",
  academic: "Academic",
  engineering: "Engineering",
  science: "Science",
  design: "Design",
  marketing: "Marketing",
  education: "Education",
  gaming: "Gaming",
  "uk-public": "UK public sector",
  "african-names": "African names and places",
};

const packName = (id: string) =>
  PACK_NAMES[id] ?? id.replace(/[-_]+/g, " ").replace(/^./, (c) => c.toUpperCase());

export const DOMAIN_PACK_RELEASES: DomainPackRelease[] = RELEASE.packs.map((p) => ({
  id: p.id,
  name: packName(p.id),
  version: p.version,
  wordCount: p.word_count,
  directTypoCount: p.direct_typo_count,
  filename: p.file,
  downloadUrl: releaseAssetUrl(p.file),
  sizeFormatted: formatBytes(p.size_bytes),
  sha256: p.sha256,
}));

const RESOURCE_DESCRIPTIONS: Record<string, string> = {
  "lexicon.bin": "Sorted word table, memory-mapped",
  "lexicon_meta.bin": "Frequency tiers, regional and morphology flags",
  "symspell_idx.bin": "Delete-distance candidate index",
  "direct_typos.bin": "High-certainty typo map",
  "context_ngram.bin": "Bigram/trigram context model",
  "abbreviations.bin": "Sentence-boundary abbreviation list",
  "exact_casing.json": "Brand and proper-noun casing",
  "confusion_sets.json": "Homophone confusion sets",
};

/** Binary artifacts inside the bundled `resources/en_base/` (hashes copied from its manifest.json at build time). */
export const BASE_LANGUAGE_BUNDLE = {
  id: "en_base",
  version: RESOURCE_BUNDLE_VERSION,
  schemaVersion: BINARY_SCHEMA_VERSION,
  wordCount: LEXICON_WORD_COUNT,
  artifacts: Object.entries(RELEASE.resources.artifacts ?? {}).map(([name, sha256]) => ({
    name,
    description: RESOURCE_DESCRIPTIONS[name] ?? "",
    sha256,
  })),
};

/** Release scope: what ships, what does not. Rendered verbatim on /download. */
export const RELEASE_INCLUDED = [
  "Fixes for spelling, sound-alike words, joined words, missing apostrophes, punctuation and capitals in every app, offline",
  "A built-in grammar model that checks each sentence when you pause and underlines what it finds",
  "Word and phrase predictions you accept with Tab, which learn from how you write",
  "Read aloud in any app with Ctrl+Alt+S, and a private year-end Typen Wrapped recap",
  `${LEXICON_WORD_COUNT.toLocaleString()}-word V2 English lexicon with EN_GB / EN_US / EN_CA / EN_AU variants`,
  "A tray icon to pause or resume, and a Settings window for everything else",
  `Custom dictionary, per-app profiles, ${DOMAIN_PACK_RELEASES.length || "built-in"} domain vocabulary packs and text snippets`,
  "Signed in-app application updates with launch-time update modal and automatic restart",
  "Every feature, for everyone: no editions, trials or licence keys",
  ...AVAILABLE_PLATFORMS.map(
    (p) => `${p.osName} build, ${PLATFORM_STATUS_LABEL[p.status].toLowerCase()} (${p.architecture})`
  ),
];

export const RELEASE_NOT_INCLUDED = [
  ...(winSigned ? [] : ["Windows Authenticode certificate signing (SmartScreen warning on first run; verify SHA-256)"]),
  // Only call a platform "not included" once something else *is* included;
  // before the first publish of a version every platform is simply still building.
  ...(AVAILABLE_PLATFORMS.length > 0 ? UPCOMING_PLATFORMS.map((p) => `${p.osName} build`) : []),
  "Wayland global key hooks without IBus (Wayland compositors require the bundled IBus input method)",
];
