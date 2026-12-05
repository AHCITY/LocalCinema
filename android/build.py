"""Dependency-free Android build using the official SDK (also see the Gradle project).

python build.py [--release] [--jdk PATH] [--sdk PATH]
Release signing: LC_KEYSTORE, LC_KEY_ALIAS, LC_STORE_PASSWORD, LC_KEY_PASSWORD.
Without a release key this produces an aligned unsigned release APK.
"""
import argparse
import os
from pathlib import Path
import subprocess
import zipfile
import shutil
import hashlib

ROOT = Path(__file__).resolve().parent
TOOLS = Path(os.environ.get("LOCALCINEMA_TOOLS", str(ROOT.parents[2] / ".android-tools")))


def run(args):
    subprocess.run([str(x) for x in args], check=True, cwd=ROOT)


def build():
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", action="store_true")
    parser.add_argument("--jdk", default=os.environ.get("JAVA_HOME", ""))
    parser.add_argument("--sdk", default=os.environ.get("ANDROID_HOME", str(TOOLS / "sdk")))
    args = parser.parse_args()
    java_home = Path(args.jdk) if args.jdk else next((TOOLS / "jdk").glob("*/bin/java.exe")).parents[1]
    sdk = Path(args.sdk)
    platform = next(sdk.glob("platforms/*/android.jar"))
    aapt = next(sdk.glob("build-tools/*/aapt2.exe"))
    bt = aapt.parent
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
    manifest = ROOT / "app/src/main/AndroidManifest.xml"
    if not args.release:
        text = manifest.read_text(encoding="utf-8").replace('<application ', '<application android:debuggable="true" ', 1)
        manifest = out / "AndroidManifest.xml"
        manifest.write_text(text, encoding="utf-8")
    run([aapt, "link", "-I", platform, "--manifest", manifest, "--java", out / "gen", "--min-sdk-version", "14", "--target-sdk-version", "28", "-o", out / "resources.ap_", out / "resources.zip"])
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
    run([java, "-cp", bt / "lib/d8.jar", "com.android.tools.r8.D8", "--min-api", "14", "--lib", platform, "--output", out / "dex", classes])
    unsigned = out / "unsigned.apk"
    shutil.copyfile(out / "resources.ap_", unsigned)
    with zipfile.ZipFile(unsigned, "a", zipfile.ZIP_DEFLATED) as apk:
        for file in (out / "dex").glob("*.dex"):
            apk.write(file, file.name)
        license_file = ROOT / "app/src/main/assets/LICENSE-LUCIDE.txt"
        apk.write(license_file, "assets/" + license_file.name)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    aligned = dist / f"LocalCinema-TV-{mode}-unsigned.apk"
    run([bt / "zipalign.exe", "-f", "4", unsigned, aligned])
    keystore = os.environ.get("LC_KEYSTORE")
    alias = os.environ.get("LC_KEY_ALIAS", "localcinema")
    if not args.release:
        key = ROOT / "debug.keystore"
        if not key.exists():
            run([keytool, "-genkeypair", "-keystore", key, "-storepass", "android", "-keypass", "android", "-alias", "androiddebugkey", "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000", "-dname", "CN=LocalCinema Debug,O=LocalCinema,C=US"])
        keystore, alias = str(key), "androiddebugkey"
        os.environ["LC_STORE_PASSWORD"] = "android"
        os.environ["LC_KEY_PASSWORD"] = "android"
    if keystore:
        apk = dist / f"LocalCinema-TV-{mode}.apk"
        run([java, "-jar", bt / "lib/apksigner.jar", "sign", "--ks", keystore, "--ks-key-alias", alias, "--ks-pass", "env:LC_STORE_PASSWORD", "--key-pass", "env:LC_KEY_PASSWORD", "--min-sdk-version", "14", "--v1-signing-enabled", "true", "--v2-signing-enabled", "true", "--out", apk, aligned])
        run([java, "-jar", bt / "lib/apksigner.jar", "verify", "--verbose", "--min-sdk-version", "14", apk])
    else:
        apk = aligned
        print("Release APK is unsigned. Supply your own release key to sign it.")
    print(f"\nAPK: {apk}\nBytes: {apk.stat().st_size}\nSHA256: {hashlib.sha256(apk.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    build()
