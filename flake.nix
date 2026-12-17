{
  description = "Nix CLI profile and dev shell for dotfiles";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    nix-darwin = {
      url = "github:nix-darwin/nix-darwin/master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    {
      nixpkgs,
      nix-darwin,
      ...
    }:
    let
      # Once nixpkgs reaches the pinned version its package wins, so the override never holds back a newer release.
      # Warn rather than throw: a throw would stop the flake.lock update before its Draft PR,
      # which lists these warnings so the obsolete security override is removed there.
      # update-flake-lock.yml parses this exact line and allowlists the name, so keep both in step.
      reachesPin =
        name: upstream: pinned:
        if nixpkgs.lib.versionAtLeast upstream.version pinned then
          nixpkgs.lib.warn "dotfiles-obsolete-override: ${name}" true
        else
          false;
      pinAtLeast =
        name: upstream: pinned: override:
        if reachesPin name upstream pinned then upstream else override;
      # The locked nixpkgs builds Brotli and its consumers together. Keep its security floor
      # while using the binary-cache derivations (including their upstream tests).
      securityOverlay =
        final: prev:
        let
          goReachesPin = reachesPin "go" prev.go "1.27.3";
        in
        {
          brotli =
            assert nixpkgs.lib.assertMsg (nixpkgs.lib.versionAtLeast prev.brotli.version "1.2.1")
              "brotli ${prev.brotli.version} predates the CVE-2026-111497 fix";
            prev.brotli;
          # CVE-2026-111943: rebuild Go CLIs when the upstream toolchain is too old.
          go = if goReachesPin then prev.go else final.go_1_27;
          buildGoModule = if goReachesPin then prev.buildGoModule else final.buildGo127Module;
        };
      # The uninstaller evaluates a separate system; preserve the security overlay there too.
      securityDarwinTools =
        { pkgs, ... }:
        let
          source = pkgs.applyPatches {
            name = "nix-darwin-security-tools";
            src = nix-darwin;
            patches = [ ./darwin/uninstaller-pkgs.patch ];
          };
        in
        {
          # Replace the default tool with the same implementation using patched packages.
          system.tools.darwin-uninstaller.enable = false;
          environment.systemPackages = [
            (pkgs.callPackage "${source}/pkgs/darwin-uninstaller" { })
          ];
        };
      # The upstream uninstaller uses the same pinned nixpkgs. Only import patched source
      # when its nested evaluation actually needs the replacement Go toolchain.
      darwinModules = [
        { nixpkgs.overlays = [ securityOverlay ]; }
      ] ++ nixpkgs.lib.optional
        (nixpkgs.lib.versionOlder nixpkgs.legacyPackages.aarch64-darwin.go.version "1.27.3")
        securityDarwinTools;
      # This dotfiles repo is macOS-only for now, so keep the shell darwin-only too.
      systems = [
        "aarch64-darwin"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems (system: f system);
      # CI builds dot-tools and runs repo checks on Linux runners, without the darwin-only CLI profile.
      toolSystems = systems ++ [ "x86_64-linux" ];
      # Build the shared tools with the standard nixpkgs package set.
      toolsFor = nixpkgs.lib.genAttrs toolSystems (
        system:
        let
          upstream = nixpkgs.legacyPackages.${system};
          moonbit = upstream.callPackage ./nix/moonbit.nix { };
        in
        {
          inherit upstream moonbit;
          dotTools = upstream.callPackage ./dot-tools/package.nix { inherit moonbit; };
        }
      );
      mkCli =
        system:
        let
          pkgs = import nixpkgs {
            inherit system;
            overlays = [ securityOverlay ];
            config.allowUnfreePredicate =
              pkg:
              builtins.elem (nixpkgs.lib.getName pkg) [
                "1password-cli"
                "terraform"
                "zsh-abbr"
              ];
          };
          selectedGoTools = pkgs.runCommand "selected-go-tools" { } ''
            mkdir -p "$out/bin"
            for bin in goimports; do
              ln -s "${pkgs.gotools}/bin/$bin" "$out/bin/$bin"
            done
          '';
          selectedRustupTools = pkgs.runCommand "selected-rustup-tools" { } ''
            mkdir -p "$out/bin"
            for bin in cargo cargo-clippy cargo-fmt cargo-miri clippy-driver rls rust-gdb rust-gdbgui rust-lldb rustc rustdoc rustfmt rustup; do
              ln -s "${pkgs.rustup}/bin/$bin" "$out/bin/$bin"
            done
          '';
          # Patch ensurepip in a copied runtime; retain Nix Python's TLS backend and CA defaults.
          # Python 3.14.9 bundles pip 26.2.2; check its ensurepip when this fires.
          dailyPython = pinAtLeast "python3" pkgs.python3 "3.14.9" (
            pkgs.stdenvNoCC.mkDerivation {
              pname = "python3";
              inherit (pkgs.python3) version;
              pipWheel = pkgs.fetchurl {
                url = "https://files.pythonhosted.org/packages/3f/06/3e4420302363fbb71be3c7f35ce042f54bfca330e3e66b3a2e3c4cca579f/pip-26.2.2-py3-none-any.whl";
                hash = "sha256-/X9N+oGQ4BQBO58I8+lz9OTCb/0XmiBIlVM6clSBOnA=";
              };
              dontUnpack = true;
              dontConfigure = true;
              dontBuild = true;
              dontStrip = true;
              dontPatchShebangs = true;
              installPhase = ''
                runHook preInstall
                mkdir -p "$out"
                cp -R "${pkgs.python3}/." "$out/"
                chmod -R u+w "$out"
                ensurepip="$out/lib/python3.14/ensurepip"
                substituteInPlace "$ensurepip/__init__.py" \
                  --replace-fail '_PIP_VERSION = "26.2.1"' '_PIP_VERSION = "26.2.2"'
                rm "$ensurepip/_bundled/pip-26.2.1-py3-none-any.whl"
                cp "$pipWheel" "$ensurepip/_bundled/pip-26.2.2-py3-none-any.whl"
                runHook postInstall
              '';
              doInstallCheck = true;
              installCheckPhase = ''
                runHook preInstallCheck
                "$out/bin/python3" -I -c 'import sys, ssl, sqlite3, ensurepip; assert ensurepip.__file__.startswith(sys.argv[1]); assert ensurepip.version() == "26.2.2"' "$out/"
                "$out/bin/python3" -I -m venv "$TMPDIR/verify-venv"
                "$TMPDIR/verify-venv/bin/python" -I -m pip --version | grep -F "pip 26.2.2 "
                runHook postInstallCheck
              '';
              meta = pkgs.python3.meta;
            }
          );
          dailyPnpm = pinAtLeast "pnpm" pkgs.pnpm "12.22.0" (
            pkgs.stdenvNoCC.mkDerivation (attrs: {
              pname = "pnpm";
              version = "12.22.0";
              src = pkgs.fetchurl {
                url = "https://registry.npmjs.org/@pnpm/exe.darwin-arm64/-/exe.darwin-arm64-${attrs.version}.tgz";
                hash = "sha512-CU0m1tFFVW2QD2PDVTsdejYGoPzhMq04l/MnwhpCuM2iBXkMXqV52kH24U5A2SYULV4Y/TTYsKL5InKZblVNvw==";
              };
              nativeBuildInputs = [ pkgs.makeWrapper ];
              dontStrip = true;
              installPhase = ''
                mkdir -p "$out/bin"
                install -m755 pnpm "$out/bin/pnpm"
                ln -s pnpm "$out/bin/pn"
                makeWrapper "$out/bin/pnpm" "$out/bin/pnpx" --add-flags dlx
                ln -s pnpx "$out/bin/pnx"
              '';
            })
          );
          # Keep the security release and its patched bundled libraries together.
          dailyNode = pinAtLeast "nodejs_24" pkgs.nodejs_24 "24.22.1" (
            pkgs.stdenvNoCC.mkDerivation (attrs: {
              pname = "nodejs";
              version = "24.22.1";
              src = pkgs.fetchurl {
                url = "https://nodejs.org/dist/v${attrs.version}/node-v${attrs.version}-darwin-arm64.tar.gz";
                hash = "sha256-icaCWT12zUQjP6U7FWMmTn3py7GJytFpE1xbT637wKc=";
              };
              dontConfigure = true;
              dontBuild = true;
              dontStrip = true;
              dontPatchShebangs = true;
              installPhase = ''
                runHook preInstall
                mkdir -p "$out"
                cp -R bin include lib share "$out/"
                runHook postInstall
              '';
              doInstallCheck = true;
              installCheckPhase = ''
                runHook preInstallCheck
                test "$("$out/bin/node" --version)" = "v${attrs.version}"
                "$out/bin/node" "$out/lib/node_modules/npm/bin/npm-cli.js" --version
                runHook postInstallCheck
              '';
              meta = {
                homepage = "https://nodejs.org/";
                license = pkgs.lib.licenses.mit;
                platforms = [ "aarch64-darwin" ];
              };
            })
          );
          cliTrust =
            let
              certificates = pkgs.cacert.override {
                blacklist = [
                  "Comodo AAA Services root"
                ];
              };
            in
            pkgs.runCommand "dotfiles-ca-certificates" { nativeBuildInputs = [ pkgs.python3 ]; } ''
              bundle="${certificates}/etc/ssl/certs/ca-no-trust-rules-bundle.crt"
              python3 - "$bundle" <<'PY'
              import hashlib
              import pathlib
              import re
              import ssl
              import sys

              blocked = {
                  "d7a7a0fb5d7e2731d771e9484ebcdef71d5f0c3e0a2948782bc83ee0ea699ef4",
                  "86a1ecba089c4a8d3bbe2734c612ba341d813e043cf9e8a862cd5c57a36bbe6b",
              }
              certificates = re.findall(
                  r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",
                  pathlib.Path(sys.argv[1]).read_text(), re.S,
              )
              if not certificates:
                  raise SystemExit("CA bundle is empty")
              for certificate in certificates:
                  fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(certificate)).hexdigest()
                  if fingerprint in blocked:
                      raise SystemExit(f"Blocked root remains in CA bundle: {fingerprint}")
              PY
              mkdir -p "$out/share/dotfiles"
              ln -s "$bundle" "$out/share/dotfiles/ca-bundle.crt"
            '';
          # Only this curl uses the verifier that blocks compromised intermediate keys.
          # nixpkgs' rustls-ffi 0.15.7 pins rustls-webpki 0.103.16 and fixes GHSA-rc3f-4j82-cmrg.
          curlRustlsFfi =
            assert pkgs.lib.assertMsg (pkgs.lib.versionAtLeast pkgs.rustls-ffi.version "0.15.7")
              "rustls-ffi ${pkgs.rustls-ffi.version} predates the rustls-webpki and GHSA-rc3f-4j82-cmrg fixes";
            pkgs.rustls-ffi;
          curlWithRustls = pkgs.curl.override {
            opensslSupport = false;
            rustlsSupport = true;
            http3Support = false; # rustls-ffi does not support QUIC yet.
            rustls-ffi = curlRustlsFfi;
          };
          dailyCurl =
            pkgs.runCommand "curl-${curlWithRustls.version}"
              {
                inherit (curlWithRustls) version;
                meta = curlWithRustls.meta // {
                  outputsToInstall = [ "out" ];
                };
                nativeBuildInputs = [ pkgs.makeWrapper ];
                passthru.rustlsFfi = curlRustlsFfi;
              }
              ''
                mkdir -p "$out/bin"
                # Plain PEM for rustls; do not inherit the installer's stale default bundle.
                makeWrapper "${pkgs.lib.getBin curlWithRustls}/bin/curl" "$out/bin/curl" \
                  --set-default CURL_CA_BUNDLE "${pkgs.cacert}/etc/ssl/certs/ca-no-trust-rules-bundle.crt"
              '';
          # 0.13.5 ships rustls-webpki 0.103.16 and the 20261021 managed-Python catalog.
          dailyUv =
            assert pkgs.lib.assertMsg (pkgs.lib.versionAtLeast pkgs.uv.version "0.13.5")
              "uv ${pkgs.uv.version} predates the patched verifier and managed-Python catalog";
            pkgs.uv;
          inherit (toolsFor.${system}) moonbit dotTools;
          mkVersionEntry = name: value: { inherit name value; };
          dailyCliPackages = with pkgs; [
            # Editor-integrated tooling that should exist in the normal shell too.
            _1password-cli
            bashInteractive
            nixd
            nixfmt
            dailyPython
            shellcheck
            shfmt
            stylua

            # Daily CLI tools owned by Nix.
            dotTools
            asdf-vm
            bat
            chezmoi
            csvlens
            dailyCurl
            delta
            direnv
            colima
            docker
            eza
            fd
            fzf
            gh
            ghq
            google-cloud-sdk
            git
            go
            gopls
            graphviz
            selectedGoTools
            jq
            lazygit
            lefthook
            neovim
            nix-direnv
            dailyNode
            pgcli
            dailyPnpm
            postgresql_18
            pspg
            ripgrep
            rust-analyzer
            selectedRustupTools
            sqruff
            # Match go install's flags so root package tests reuse its compiled dependencies.
            (terraform.overrideAttrs (old: {
              checkFlags = (old.checkFlags or [ ]) ++ [ "-trimpath" ];
            }))
            tmux
            yq-go # Go implementation behind the `yq` command.
            zsh-abbr
            zsh-autosuggestions
            ruff
            dailyUv
            herdr
          ];
          directToolVersions = nixpkgs.lib.concatMap (
            package:
            let
              name = nixpkgs.lib.getName package;
            in
            if
              builtins.elem name [
                "selected-go-tools"
                "selected-rustup-tools"
              ]
            then
              [ ]
            else
              [ (mkVersionEntry name (package.version or "unknown")) ]
          ) dailyCliPackages;
          toolVersions = builtins.listToAttrs (
            directToolVersions
            ++ [
              (mkVersionEntry "goimports" pkgs.gotools.version)
              (mkVersionEntry "rustup shims" pkgs.rustup.version)
            ]
          );
          cliProfile = pkgs.buildEnv {
            name = "dotfiles-cli";
            paths = dailyCliPackages ++ [ cliTrust ];
            pathsToLink = [
              "/bin"
              "/share"
            ];
            # Keep every PostgreSQL output alive through GC; Nix cannot rebuild only the removed ones.
            postBuild = ''
              printf '%s\n' ${nixpkgs.lib.escapeShellArgs pkgs.postgresql_18.all} > "$out/gc-roots"
            '';
          };
        in
        {
          inherit
            pkgs
            dotTools
            moonbit
            toolVersions
            dailyCliPackages
            dailyCurl
            dailyNode
            dailyPython
            dailyPnpm
            dailyUv
            cliProfile
            cliTrust
            ;
        };
      # Evaluate each system's package set once for every output.
      cliFor = forAllSystems mkCli;
    in
    {
      packages = nixpkgs.lib.genAttrs toolSystems (
        system:
        {
          dot-tools = toolsFor.${system}.dotTools;
          inherit (toolsFor.${system}) moonbit;
        }
        // nixpkgs.lib.optionalAttrs (cliFor ? ${system}) (
          let
            cli = cliFor.${system};
          in
          {
            cli = cli.cliProfile;
            uv = cli.dailyUv;
            curl = cli.dailyCurl;
            python3 = cli.dailyPython;
            rustup = cli.pkgs.rustup;
            nodejs = cli.dailyNode;
            pnpm = cli.dailyPnpm;
            ca-certificates = cli.cliTrust;
            default = cli.cliProfile;
          }
        )
      );

      devShells = nixpkgs.lib.genAttrs toolSystems (
        system:
        nixpkgs.lib.optionalAttrs (cliFor ? ${system}) (
          let
            cli = cliFor.${system};
          in
          {
            default = cli.pkgs.mkShell {
              packages = cli.dailyCliPackages;

              shellHook = ''
                export SSL_CERT_FILE="${cli.cliTrust}/share/dotfiles/ca-bundle.crt"
                export NIX_SSL_CERT_FILE="$SSL_CERT_FILE"
                export CURL_CA_BUNDLE="$SSL_CERT_FILE"
                export REQUESTS_CA_BUNDLE="$SSL_CERT_FILE"
                export PIP_CERT="$SSL_CERT_FILE"
                echo "Entered the dotfiles Nix shell."
              '';
            };
          }
        )
        // (
          let
            inherit (toolsFor.${system}) upstream dotTools;
            # The repository tests run these tools without compiling C/C++.
            ci = upstream.mkShellNoCC {
              packages = with upstream; [
                bashInteractive
                chezmoi
                git
                jq
                lefthook
                # The hook tests resolve SSH remotes with `ssh -G`; Linux runners lack zsh.
                openssh
                python3
                ruff
                yq-go
                zsh
              ];
            };
          in
          {
            inherit ci;
            # Only the full suite runs agent-hooks from dot-tools.
            test = upstream.mkShellNoCC {
              inputsFrom = [ ci ];
              packages = [ dotTools ];
            };
          }
        )
      );

      formatter = forAllSystems (
        system:
        let
          cli = cliFor.${system};
        in
        cli.pkgs.nixfmt-tree
      );

      lib.toolVersions = forAllSystems (
        system:
        let
          cli = cliFor.${system};
        in
        cli.toolVersions
      );

      darwinConfigurations = {
        personal = nix-darwin.lib.darwinSystem {
          modules = darwinModules ++ [ ./darwin/hosts/personal.nix ];
        };

        work = nix-darwin.lib.darwinSystem {
          modules = darwinModules ++ [ ./darwin/hosts/work.nix ];
        };
      };
    };
}
