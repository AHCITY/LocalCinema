"""Build a separate, emulator-only instrumentation APK. Never installs anything."""
import os
from pathlib import Path
import subprocess
import zipfile
import shutil

root = Path(__file__).resolve().parents[1]
tools = Path(os.environ.get("LOCALCINEMA_TOOLS", str(root.parents[2] / ".android-tools")))
jdk = next((tools / "jdk").glob("*/bin/java.exe")).parents[1]
sdk = tools / "sdk"
platform = next(sdk.glob("platforms/*/android.jar"))
bt = next(sdk.glob("build-tools/*/aapt2.exe")).parent
out = root / "build/tests"
out.mkdir(parents=True, exist_ok=True)
for leaf in ["classes", "dex"]:
    (out / leaf).mkdir(exist_ok=True)


def run(args):
    subprocess.run([str(x) for x in args], check=True)


run([bt / "aapt2.exe", "link", "-I", platform, "--manifest", root / "app/src/androidTest/AndroidManifest.xml", "-o", out / "resources.apk"])
sources = list((root / "app/src/androidTest/java").rglob("*.java"))
boot_classpath = os.pathsep.join(map(str, [platform, bt / "core-lambda-stubs.jar"]))
run([jdk / "bin/javac.exe", "-source", "8", "-target", "8", "-encoding", "UTF-8", "-bootclasspath", boot_classpath, "-classpath", root / "build/debug/classes.jar", "-d", out / "classes"] + sources)
with zipfile.ZipFile(out / "classes.jar", "w") as archive:
    for file in (out / "classes").rglob("*.class"):
        archive.write(file, file.relative_to(out / "classes").as_posix())
run([jdk / "bin/java.exe", "-cp", bt / "lib/d8.jar", "com.android.tools.r8.D8", "--min-api", "14", "--lib", platform, "--classpath", root / "build/debug/classes.jar", "--output", out / "dex", out / "classes.jar"])
shutil.copyfile(out / "resources.apk", out / "unsigned.apk")
with zipfile.ZipFile(out / "unsigned.apk", "a", zipfile.ZIP_DEFLATED) as archive:
    archive.write(out / "dex/classes.dex", "classes.dex")
run([bt / "zipalign.exe", "-f", "4", out / "unsigned.apk", out / "aligned.apk"])
os.environ["LC_TEST_PASSWORD"] = "android"
run([jdk / "bin/java.exe", "-jar", bt / "lib/apksigner.jar", "sign", "--ks", root / "debug.keystore", "--ks-pass", "env:LC_TEST_PASSWORD", "--out", out / "LocalCinema-tests.apk", out / "aligned.apk"])
print(out / "LocalCinema-tests.apk")
