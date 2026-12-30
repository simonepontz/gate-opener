#!/bin/bash
# Runs inside an empty ARM64 Debian 13 container, as root. See scripts/test_install.sh.
# Installs, configures, runs, upgrades, rolls back and removes the real package.
set -euo pipefail

say() { echo; echo "== $*"; }
fail() { echo "FAILED: $*" >&2; exit 1; }
rights() { stat -c '%a %U:%G' "$1"; }

here=$(dirname "$(readlink -f "$0")")
config=/etc/gate-opener/config.yaml
sample=/usr/lib/gate-opener/python/gate_opener/assets/sample.jpg

say "install"
mkdir /tmp/work
tar -xzf /dist/gate-opener-*-pi.tar.gz -C /tmp/work
folder=$(echo /tmp/work/gate-opener-*)
dpkg-deb -c "$folder"/*.deb > /tmp/content
if grep -E 'yolo-v9|cct_xs' /tmp/content; then fail "a model is in the package"; fi
"$folder/install.sh" --no-setup
[ "$(rights /var/lib/gate-opener/models/cct_xs_v2_global.onnx)" = "644 root:root" ] || fail "rights of the models"
version=$(dpkg-query -W -f='${Version}' gate-opener)
gate-opener --version | grep -Fx "$version"
[ "$(rights $config)" = "640 root:gate-opener" ] || fail "rights of config.yaml"
[ "$(rights /etc/gate-opener/secrets.yaml)" = "600 root:root" ] || fail "rights of secrets.yaml"
grep -q video <<<"$(id gate-opener)" || fail "the user is not in the video group"
dpkg --verify gate-opener

say "camera library and recognition"
/usr/bin/python3 -c "import picamera2"
gate-opener image $sample | tee /tmp/read
grep -q WV374ZT /tmp/read || fail "test picture not read"

say "setup"
/usr/bin/python3 "$here/fake_home_assistant.py" /tmp/commands &
sleep 5
printf '127.0.0.1:8123\ncover.gate\ntest-token\nWV374ZT\n' | gate-opener setup 2>/dev/null
grep -q 'ha_token: "test-token"' /etc/gate-opener/secrets.yaml || fail "token not saved"
if grep -q test-token $config; then fail "the token is in config.yaml"; fi
[ "$(rights $config)" = "640 root:gate-opener" ] || fail "rights of config.yaml after setup"
[ "$(rights /etc/gate-opener/secrets.yaml)" = "600 root:root" ] || fail "rights of secrets.yaml after setup"

say "install again keeps the settings"
sed -i -e 's/^  type: [^#]*/  type: file /' -e "s|^  device: [^#]*|  device: $sample |" \
    -e 's/^  roi: .*/  roi: [0.0, 0.0, 1.0, 1.0]/' -e '/^motion:/,/enabled/s/enabled: true/enabled: false/' $config
cp -p $config /tmp/config.before
"$folder/install.sh" --no-setup | tail -n 1
cmp $config /tmp/config.before || fail "settings changed"

say "run as the service user, first in test mode, then live"
run_service() {
    install -d -o gate-opener /tmp/run /tmp/credentials
    install -m 400 -o gate-opener /etc/gate-opener/secrets.yaml /tmp/credentials/secrets.yaml
    setpriv --reuid gate-opener --regid gate-opener --init-groups env HOME=/tmp/run RUNTIME_DIRECTORY=/tmp/run \
        CREDENTIALS_DIRECTORY=/tmp/credentials timeout "${SERVICE_SECONDS:-30}" gate-opener run 2>&1 | tee /tmp/log || true
}
run_service
grep -q "dry run: would open the gate for WV374ZT" /tmp/log || fail "no opening in test mode"
[ ! -e /tmp/commands ] || fail "a command was sent in test mode"
grep -q '"width": 640' /tmp/run/status.json || fail "no status for the doctor"
gate-opener enable
run_service
grep -Fxq /api/services/cover/open_cover /tmp/commands || fail "no command in live mode"
[ "$(wc -l < /tmp/commands)" = 1 ] || fail "more than one command"
cp -p $config /tmp/config.before

say "doctor"
gate-opener doctor || fail "doctor"

say "upgrade and rollback"
dpkg-deb -R "$folder"/gate-opener_*.deb /tmp/newer
sed -i 's/^Version: .*/Version: 99.0.0/' /tmp/newer/DEBIAN/control
mkdir /tmp/next
cp "$folder"/{install.sh,fetch_models.py,models.toml} /tmp/next
dpkg-deb -Znone -b /tmp/newer /tmp/next/gate-opener_99.0.0_arm64.deb >/dev/null
sums() { (cd /tmp/next && sha256sum gate-opener_* install.sh fetch_models.py models.toml > SHA256SUMS); }
cp /tmp/next/models.toml /tmp/models.toml
sed -i 's/^sha256 = "8031/sha256 = "0000/' /tmp/next/models.toml
sums
if /tmp/next/install.sh --no-setup 2>/dev/null; then fail "wrong model accepted"; fi
[ "$(dpkg-query -W -f='${Version}' gate-opener)" = "$version" ] || fail "upgraded without the models"
gate-opener image $sample > /tmp/read
grep -q WV374ZT /tmp/read || fail "a failed upgrade broke the installed version"
cp /tmp/models.toml /tmp/next/models.toml
sums
# Make the installed version look like one from before the search settings: they are not in
# config.yaml, and not in the two copies of the example file in its saved package.
no_search() { sed -i -e '/^search:/,/^  rescan_s:/d' "$1"; }
saved=$(echo /var/lib/gate-opener/packages/gate-opener_"$version"_*.deb)
dpkg-deb -R "$saved" /tmp/older
no_search /tmp/older/usr/share/gate-opener/config.example.yaml
no_search /tmp/older/usr/lib/gate-opener/python/gate_opener/assets/config.example.yaml
dpkg-deb -Znone -b /tmp/older "$saved" >/dev/null
no_search $config
cp -p $config /tmp/config.before
/tmp/next/install.sh --no-setup | tail -n 1
[ "$(dpkg-query -W -f='${Version}' gate-opener)" = 99.0.0 ] || fail "not upgraded"
grep -q '^search:' $config || fail "the upgrade did not add the new settings"
if diff /tmp/config.before $config | grep '^<'; then fail "the upgrade changed the settings"; fi
[ "$(rights $config)" = "640 root:gate-opener" ] || fail "rights of config.yaml after the upgrade"
gate-opener doctor || fail "doctor after the upgrade"
gate-opener rollback | grep "older version does not know it: search" || fail "rollback kept unknown settings"
[ "$(dpkg-query -W -f='${Version}' gate-opener)" = "$version" ] || fail "not rolled back"
diff -B /tmp/config.before $config || fail "the rollback changed the settings"
[ "$(rights /etc/gate-opener/config.yaml.99.0.0)" = "640 root:root" ] || fail "rights of the saved config.yaml"

say "a damaged file is refused"
echo x >> /tmp/next/gate-opener_99.0.0_arm64.deb
if /tmp/next/install.sh --no-setup 2>/dev/null; then fail "damaged file accepted"; fi

say "remove keeps the settings, purge deletes them"
apt-get remove -y gate-opener >/dev/null
[ -e $config ] || fail "remove deleted the settings"
apt-get purge -y gate-opener >/dev/null
for left in /etc/gate-opener /var/lib/gate-opener /usr/lib/gate-opener; do
    [ ! -e $left ] || fail "$left is still there"
done
if getent passwd gate-opener; then fail "the user is still there"; fi

say "all install tests passed"
