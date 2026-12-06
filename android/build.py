"""Dependency-free Android build using the official SDK (also see the Gradle project).

python build.py [--release | --release --existing-signing-key] [--jdk PATH] [--sdk PATH]
Release signing: LC_KEYSTORE, LC_KEY_ALIAS, LC_STORE_PASSWORD, LC_KEY_PASSWORD.
Use --existing-signing-key to preserve upgrades from previous LocalCinema APKs.
"""
import argparse
import os
from pathlib import Path
import subprocess
import zipfile
import shutil
import hashlib
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
TOOLS = Path(os.environ.get("LOCALCINEMA_TOOLS", str(ROOT.parents[2] / ".android-tools")))
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
EXISTING_CERTIFICATE = "544dfe8d5c21963522de4a7cefe8b6207447baa4a354b9e834b2e3d27b62839b"


def run(args):
    subprocess.run([str(x) for x in args], check=True, cwd=ROOT)


def build():
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", action="store_true")
    parser.add_argument("--existing-signing-key", action="store_true",
                        help="Sign a production build with the existing LocalCinema sideload key.")
    parser.add_argument("--jdk", default=os.environ.get("JAVA_HOME", ""))
    parser.add_argument("--sdk", default=os.environ.get("ANDROID_HOME", str(TOOLS / "sdk")))
    args = parser.parse_args()
    key = ROOT / "debug.keystore"
    if args.existing_signing_key and not args.release:
        parser.error("--existing-signing-key requires --release")
    if args.existing_signing_key and not key.is_file():
        parser.error("Restore the existing LocalCinema signing key before building an upgrade.")
    java_home = Path(args.jdk) if args.jdk else next((TOOLS / "jdk").glob("*/bin/java.exe")).parents[1]
    sdk = Path(args.sdk)
    manifest = ROOT / "app/src/main/AndroidManifest.xml"
    uses_sdk = ET.parse(manifest).getroot().find("uses-sdk")
    min_sdk = uses_sdk.attrib[ANDROID_NS + "minSdkVersion"]
    target_sdk = uses_sdk.attrib[ANDROID_NS + "targetSdkVersion"]
    platform = sdk / f"platforms/android-{target_sdk}/android.jar"
    if not platform.is_file():
        parser.error(f"Install Android SDK Platform {target_sdk} in {sdk}.")
    build_tools = sdk / "build-tools"
    candidates = (build_tools / "35.0.0", build_tools / "android-15")
    bt = next((candidate for candidate in candidates if (candidate / "aapt2.exe").is_file()), None)
    if bt is None:
        parser.error(f"Install Android SDK Build Tools 35.0.0 in {sdk}.")
    aapt = bt / "aapt2.exe"
    mode = "release" if args.release else "debug"
    out = ROOT / "build" / mode
    out.mkdir(parents=True, exist_ok=True)
    for folder in ("classes", "gen", "dex"):
        target = (out / folder).resolve()
        if not target.is_relative_to((ROOT / "build").resolve()):
            raise RuntimeError("Invalid output directory")
        if target.exists():
            shutil.rmtree(target)
        target.mkdir()
    java = java_home / "bin/java.exe"
    javac = java_home / "bin/javac.exe"
    keytool = java_home / "bin/keytool.exe"
    resources = ROOT / "app/src/main/res"
    run([aapt, "compile", "--dir", resources, "-o", out / "resources.zip"])
    if not args.release:
        text = manifest.read_text(encoding="utf-8").replace('<application ', '<application android:debuggable="true" ', 1)
        manifest = out / "AndroidManifest.xml"
        manifest.write_text(text, encoding="utf-8")
    run([aapt, "link", "-I", platform, "--manifest", manifest, "--java", out / "gen", "-o", out / "resources.ap_", out / "resources.zip"])
    sources = list((ROOT / "app/src/main/java").rglob("*.java")) + list((out / "gen").rglob("*.java"))
    source_list = out / "sources.txt"
    source_list.write_text("\n".join('"' + p.as_posix() + '"' for p in sources), encoding="utf-8")
    # Match the SDK's Java 8 compile classpath. D8 rewrites lambdas for old Android;
    # the stubs themselves are compile-only and are never included in the APK.
    boot_classpath = os.pathsep.join(map(str, [platform, bt / "core-lambda-stubs.jar"]))
    run([javac, "-encoding", "UTF-8", "-source", "8", "-target", "8", "-bootclasspath", boot_classpath, "-d", out / "classes", "@" + str(source_list)])
    classes = out / "classes.jar"
    with zipfile.ZipFile(classes, "w") as jar:
        for file in (out / "classes").rglob("*.class"):
            jar.write(file, file.relative_to(out / "classes").as_posix())
    run([java, "-cp", bt / "lib/d8.jar", "com.android.tools.r8.D8", "--min-api", min_sdk, "--lib", platform, "--output", out / "dex", classes])
    unsigned = out / "unsigned.apk"
    shutil.copyfile(out / "resources.ap_", unsigned)
    with zipfile.ZipFile(unsigned, "a", zipfile.ZIP_DEFLATED) as apk:
        for file in (out / "dex").glob("*.dex"):
            apk.write(file, file.name)
        license_file = ROOT / "app/src/main/assets/LICENSE-LUCIDE.txt"
        apk.write(license_file, "assets/" + license_file.name)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    name = "LocalCinema-Android-release" if args.release else "LocalCinema-TV-debug"
    aligned = dist / f"{name}-unsigned.apk"
    run([bt / "zipalign.exe", "-f", "4", unsigned, aligned])
    keystore = os.environ.get("LC_KEYSTORE")
    alias = os.environ.get("LC_KEY_ALIAS", "localcinema")
    if not args.release or args.existing_signing_key:
        if not key.exists():
            run([keytool, "-genkeypair", "-keystore", key, "-storepass", "android", "-keypass", "android", "-alias", "androiddebugkey", "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000", "-dname", "CN=LocalCinema Debug,O=LocalCinema,C=US"])
        keystore, alias = str(key), "androiddebugkey"
        os.environ["LC_STORE_PASSWORD"] = "android"
        os.environ["LC_KEY_PASSWORD"] = "android"
    if keystore:
        apk = dist / f"{name}.apk"
        if args.release:
            apk = out / f"{name}.apk"
        run([java, "-jar", bt / "lib/apksigner.jar", "sign", "--ks", keystore, "--ks-key-alias", alias, "--ks-pass", "env:LC_STORE_PASSWORD", "--key-pass", "env:LC_KEY_PASSWORD", "--min-sdk-version", min_sdk, "--v1-signing-enabled", "true", "--v2-signing-enabled", "true", "--out", apk, aligned])
        verification = subprocess.check_output([str(java), "-jar", str(bt / "lib/apksigner.jar"),
            "verify", "--verbose", "--print-certs", "--min-sdk-version", min_sdk, str(apk)], cwd=ROOT, text=True)
        print(verification)
        if args.existing_signing_key and f"certificate SHA-256 digest: {EXISTING_CERTIFICATE}" not in verification:
            raise ValueError("Signing certificate does not match previously distributed LocalCinema APKs.")
        if args.release:
            verified = dist / apk.name
            apk.replace(verified)
            apk = verified
    else:
        apk = aligned
        print("Release APK is unsigned. Supply your own release key to sign it.")
    print(f"\nAPK: {apk}\nBytes: {apk.stat().st_size}\nSHA256: {hashlib.sha256(apk.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    build()
