## 1.45.1

### Bug Fixes 🐛

- (sentry-kube) Move to sentry-sdk 3 by @joshuarli with @sentry-junior in [#312](https://github.com/getsentry/sentry-infra-tools/pull/312)

### Internal Changes 🔧

- Pin GitHub Actions, scope workflow credentials, and audit with zizmor by @joshuarli with @sentry-junior in [#223](https://github.com/getsentry/sentry-infra-tools/pull/223)
- Manage dependencies with uv and simplify devenv sync by @joshuarli with @sentry-junior in [#309](https://github.com/getsentry/sentry-infra-tools/pull/309)
- Move to Python 3.13.18, set only in .python-version by @joshuarli with @sentry-junior in [#308](https://github.com/getsentry/sentry-infra-tools/pull/308)

## 1.45.0

### New Features ✨

- (sentry-kube) Add --version flag by @tnt-sentry with @sentry-junior in [#306](https://github.com/getsentry/sentry-infra-tools/pull/306)

### Bug Fixes 🐛

- (argocd-sync) Clear autosync_on entries when turning autosync off by @tnt-sentry with @sentry-junior in [#307](https://github.com/getsentry/sentry-infra-tools/pull/307)

## 1.44.0

### New Features ✨

- (argocd-sync) Require a reason to turn autosync off by @tnt-sentry with @sentry-junior in [#299](https://github.com/getsentry/sentry-infra-tools/pull/299)
- (render) Respect legacy_materialization for Helm values by @tnt-sentry with @sentry-junior in [#305](https://github.com/getsentry/sentry-infra-tools/pull/305)

## 1.43.1

### Bug Fixes 🐛

- (config_blob) Omit empty producer_physical_topic_override by @lvthanh03 in [#304](https://github.com/getsentry/sentry-infra-tools/pull/304)

## 1.43.0

### New Features ✨

- (cluster) Various cluster upgrade improvements by @chazdnato in [#303](https://github.com/getsentry/sentry-infra-tools/pull/303)

### Bug Fixes 🐛

- (run-pod) Use the consolidated getsentry web deployment on single-tenant by @mwarkentin with @sentry-junior in [#302](https://github.com/getsentry/sentry-infra-tools/pull/302)

## 1.42.6

### New Features ✨

- (config_blob) Apply client config overrides to topics by @lvthanh03 in [#300](https://github.com/getsentry/sentry-infra-tools/pull/300)

## 1.42.5

### New Features ✨

#### Config Blob

- Allow overriding client configs in physical topics by @bmckerry in [#298](https://github.com/getsentry/sentry-infra-tools/pull/298)
- Pass cluster config through to the blob by @lvthanh03 in [#297](https://github.com/getsentry/sentry-infra-tools/pull/297)

### Bug Fixes 🐛

- (deps) Raise gitpython and black minimum versions by @oioki and @claude in [#286](https://github.com/getsentry/sentry-infra-tools/pull/286)

### Internal Changes 🔧

- (config_blob) Make --schema-dir required by @bmckerry in [#296](https://github.com/getsentry/sentry-infra-tools/pull/296)
- (deps) Switch PyPI index to Socket Firewall by @oioki and @claude in [#279](https://github.com/getsentry/sentry-infra-tools/pull/279)
- (lint) Replace black and isort with ruff by @mwarkentin with @sentry-junior in [#294](https://github.com/getsentry/sentry-infra-tools/pull/294)
- Ignore ruff migration commit in git blame by @mwarkentin with @sentry-junior in [#295](https://github.com/getsentry/sentry-infra-tools/pull/295)

## 1.42.4

### New Features ✨

#### Config Blob

- Add schema validation by @bmckerry in [#292](https://github.com/getsentry/sentry-infra-tools/pull/292)
- Add consumer_config fields by @bmckerry in [#291](https://github.com/getsentry/sentry-infra-tools/pull/291)

### Internal Changes 🔧

- (validator) Remove default schema legend by @bmckerry in [#290](https://github.com/getsentry/sentry-infra-tools/pull/290)

## 1.42.3

### Bug Fixes 🐛

- (config_blob) Remove null keys from blob dict by @bmckerry in [#289](https://github.com/getsentry/sentry-infra-tools/pull/289)

## 1.42.2

### Bug Fixes 🐛

- (config_blob) Add top-level key by @bmckerry in [#288](https://github.com/getsentry/sentry-infra-tools/pull/288)

## 1.42.1

- temp(config_blob): add shim for splitting sliced topics into separate… by @bmckerry in [#287](https://github.com/getsentry/sentry-infra-tools/pull/287)

## 1.42.0

### New Features ✨

- (config) Add script for materializing Arroyo config blob by @bmckerry in [#283](https://github.com/getsentry/sentry-infra-tools/pull/283)
- (sentry-kube) Cluster upgrade survives API blips and interrupted runs by @chazdnato in [#282](https://github.com/getsentry/sentry-infra-tools/pull/282)

### Bug Fixes 🐛

- (pr-approver) Skip whitespace-only lines in approver config by @dmajere in [#285](https://github.com/getsentry/sentry-infra-tools/pull/285)
- (sentry-kube) Don't report to Sentry in CI or under pytest by @sentry-junior in [#280](https://github.com/getsentry/sentry-infra-tools/pull/280)
- Align autosync and selfheal hyphenation by @markstory in [#281](https://github.com/getsentry/sentry-infra-tools/pull/281)

### Documentation 📚

- (run-pod) Drop envdir++ from the getsentry examples by @oioki in [#284](https://github.com/getsentry/sentry-infra-tools/pull/284)

## 1.41.0

### New Features ✨

- (sentry-kube) Use debug image in run-pod and debug by @oioki and @claude in [#276](https://github.com/getsentry/sentry-infra-tools/pull/276)

### Internal Changes 🔧

- (release) Bump craft to 3.9.0 and update config by @BYK with @sentry-junior in [#274](https://github.com/getsentry/sentry-infra-tools/pull/274)
- Bump Python to 3.11.18 by @oioki in [#278](https://github.com/getsentry/sentry-infra-tools/pull/278)

## 1.40.2

### New Features ✨

- (config_builder) Decouple shared_configs structure from config_builder by @bmckerry in [#273](https://github.com/getsentry/sentry-infra-tools/pull/273)
- (options) Adds the ability to use the sentry-options breakglass in different namespaces by @kenzoengineer in [#277](https://github.com/getsentry/sentry-infra-tools/pull/277)
- (sentry-kube) Make `cluster upgrade` serial and verified, add `cluster watch` by @chazdnato in [#275](https://github.com/getsentry/sentry-infra-tools/pull/275)

### Other

- sentry-kube: argocd-sync command for autosync and self-heal by @tnt-sentry in [#270](https://github.com/getsentry/sentry-infra-tools/pull/270)

## 1.40.1

- sentry-kube: opt-in placeholder tag for offline image helpers by @tnt-sentry in [#264](https://github.com/getsentry/sentry-infra-tools/pull/264)

## 1.40.0

### Internal Changes 🔧

- (iap-service) Missed labels override in additional resources by @dmajere in [#269](https://github.com/getsentry/sentry-infra-tools/pull/269)

## 1.39.0

### Internal Changes 🔧

- (iap-service) Allow to specify service labels by @dmajere in [#268](https://github.com/getsentry/sentry-infra-tools/pull/268)

## 1.38.0

### New Features ✨

- (sentry-kube) Support region overrides in \_sk_flags.yaml by @mwarkentin in [#266](https://github.com/getsentry/sentry-infra-tools/pull/266)

### Internal Changes 🔧

- (sentry-kube) Remove detect-drift command and Linear/Jira drift clients by @sentry-junior in [#263](https://github.com/getsentry/sentry-infra-tools/pull/263)

## 1.37.0

### New Features ✨

- (helm) Opt helm services into rendering CRDs via \_sk_flags.yaml by @mwarkentin in [#265](https://github.com/getsentry/sentry-infra-tools/pull/265)

## 1.36.0

### Bug Fixes 🐛

- (sentry-kube) Make debug containers usable for getsentry pods by @oioki in [#262](https://github.com/getsentry/sentry-infra-tools/pull/262)

## 1.35.1

### Bug Fixes 🐛

- (sentry-kube) Print the credential fetch command to stderr by @mwarkentin in [#261](https://github.com/getsentry/sentry-infra-tools/pull/261)

## 1.35.0

### New Features ✨

#### Sentry Kube

- Add `cluster nodepools` by @mwarkentin in [#258](https://github.com/getsentry/sentry-infra-tools/pull/258)
- Add `cluster versions` and `cluster upgrade` subcommands by @mwarkentin in [#255](https://github.com/getsentry/sentry-infra-tools/pull/255)
- Add `cluster network` for GKE cluster networking by @mwarkentin in [#254](https://github.com/getsentry/sentry-infra-tools/pull/254)

### Internal Changes 🔧

- Speed up dependency and kube-linter installs by @mwarkentin in [#260](https://github.com/getsentry/sentry-infra-tools/pull/260)

## 1.34.2

### New Features ✨

- (sentry-kube) Add options subcommand breakglass by @joshuarli in [#252](https://github.com/getsentry/sentry-infra-tools/pull/252)

### Bug Fixes 🐛

- (sentry-kube) Default run-pod to getsentry-control in control silo by @oioki in [#256](https://github.com/getsentry/sentry-infra-tools/pull/256)

### Other

- render_services: skip legacy materialization per service by @tnt-sentry in [#257](https://github.com/getsentry/sentry-infra-tools/pull/257)
- fix cloudbuild by @joshuarli in [#253](https://github.com/getsentry/sentry-infra-tools/pull/253)

## 1.34.1

- kube: copy consolidated values without copy.deepcopy by @tnt-sentry in [#249](https://github.com/getsentry/sentry-infra-tools/pull/249)
- kube: cache the jinja environment per service by @tnt-sentry in [#248](https://github.com/getsentry/sentry-infra-tools/pull/248)
- config: cache the parsed config file by path by @tnt-sentry in [#247](https://github.com/getsentry/sentry-infra-tools/pull/247)

## 1.34.0

- kube: cache consolidated service values by @tnt-sentry in [#246](https://github.com/getsentry/sentry-infra-tools/pull/246)

## 1.33.0

### Bug Fixes 🐛

- (sentry-kube) Collapse gocd and script-runner Sentry environments by @mwarkentin in [#245](https://github.com/getsentry/sentry-infra-tools/pull/245)

## 1.32.3

- No documented changes.

## 1.32.1

### Bug Fixes 🐛

- (ext) Register cronjob_image entry point in the released package by @oioki in [#238](https://github.com/getsentry/sentry-infra-tools/pull/238)

## 1.32.0

### New Features ✨

- (ext) Add cronjob_image macro for SHA-pinned CronJob deploys by @oioki in [#237](https://github.com/getsentry/sentry-infra-tools/pull/237)

### Internal Changes 🔧

- Remove XDS envoy extensions by @oioki in [#236](https://github.com/getsentry/sentry-infra-tools/pull/236)
- Remove EnvoyNativeSidecar extension by @oioki in [#235](https://github.com/getsentry/sentry-infra-tools/pull/235)

## 1.31.0

- No documented changes.

## 0.31.0

### Bug Fixes 🐛

- Make render_services exit non-zero on materialization failures by @mwarkentin in [#232](https://github.com/getsentry/sentry-infra-tools/pull/232)

## 1.30.3

### Bug Fixes 🐛

- (debug) Pass namespace to kubectl command by @Dav1dde in [#230](https://github.com/getsentry/sentry-infra-tools/pull/230)

### Other

- Adds more custom types to be excluded in run-job. by @ellisonmarks in [#231](https://github.com/getsentry/sentry-infra-tools/pull/231)
- rm(ext): Remove unused macro by @dmajere in [#229](https://github.com/getsentry/sentry-infra-tools/pull/229)

## 1.30.2

### Internal Changes 🔧

- Don't enforce stage match for non-CI work by @rgibert in [#228](https://github.com/getsentry/sentry-infra-tools/pull/228)

## 1.30.1

### Internal Changes 🔧

- (dd) Don't report events for non-prod regions by @rgibert in [#227](https://github.com/getsentry/sentry-infra-tools/pull/227)

## 1.30.0

### Internal Changes 🔧

- (iap) Handle non-gke clusters better by @rgibert in [#226](https://github.com/getsentry/sentry-infra-tools/pull/226)

### Other

- Create the first revision of the secret if one doesn't exist yet by @BojanOro in [#225](https://github.com/getsentry/sentry-infra-tools/pull/225)

## 1.29.2

### Bug Fixes 🐛

- Add resource requests/limits to init-geoip container by @mwarkentin in [#221](https://github.com/getsentry/sentry-infra-tools/pull/221)

### Internal Changes 🔧

- (apply) Add only-canary flag for apply by @dmajere in [#219](https://github.com/getsentry/sentry-infra-tools/pull/219)

## 1.29.1

### Bug Fixes 🐛

- Add resource requests/limits to init-sysctl containers by @mwarkentin in [#220](https://github.com/getsentry/sentry-infra-tools/pull/220)

## 1.29.0

### New Features ✨

- Add service-level server-side apply flags by @mwarkentin in [#217](https://github.com/getsentry/sentry-infra-tools/pull/217)

### Bug Fixes 🐛

- (diff) Handle kubectl diff exit code 1 correctly by @mwarkentin in [#218](https://github.com/getsentry/sentry-infra-tools/pull/218)

## 1.28.0

### New Features ✨

- Add EnvoyNativeSidecar extension for Kubernetes native sidecar support by @mwarkentin in [#215](https://github.com/getsentry/sentry-infra-tools/pull/215)

### Documentation 📚

- Add ExternalMacro usage guide to libsentrykube README by @mwarkentin in [#216](https://github.com/getsentry/sentry-infra-tools/pull/216)

## 1.27.0

### New Features ✨

- (iap) Auto-create kubeconfig when missing by @rgibert in [#212](https://github.com/getsentry/sentry-infra-tools/pull/212)

### Bug Fixes 🐛

- (k8s) Improve server-side apply support in sentry-kube apply/diff by @BojanOro in [#210](https://github.com/getsentry/sentry-infra-tools/pull/210)

## 1.26.0

### New Features ✨

- Add `get-clusters` command to list clusters by region by @mwarkentin in [#213](https://github.com/getsentry/sentry-infra-tools/pull/213)

### Bug Fixes 🐛

- Add `--dns-endpoint` param to the auth suggestion message by @oioki in [#211](https://github.com/getsentry/sentry-infra-tools/pull/211)

## 1.25.5

### Bug Fixes 🐛

- Update workspace_root() to support git worktrees by @rgibert in [#209](https://github.com/getsentry/sentry-infra-tools/pull/209)

### Other

- updated methods to surface errors messages to make issues more useful by @ghengiskhanh in [#204](https://github.com/getsentry/sentry-infra-tools/pull/204)

## 1.25.4

### New Features ✨

- (validate) Add --include-region by @rgibert in [#205](https://github.com/getsentry/sentry-infra-tools/pull/205)
- Add support for cli_config to set stage by @rgibert in [#206](https://github.com/getsentry/sentry-infra-tools/pull/206)

### Internal Changes 🔧

- (release) Fix changelog-preview permissions by @BYK in [#199](https://github.com/getsentry/sentry-infra-tools/pull/199)
- Better handling of missing clusters by @rgibert in [#202](https://github.com/getsentry/sentry-infra-tools/pull/202)

### Other

- Remove OAuth credentials option from IAP macro by @BojanOro in [#190](https://github.com/getsentry/sentry-infra-tools/pull/190)

## 1.25.3

- Removes deprecated pkg_resources, replacing with builtin importlib. by @ellisonmarks in [#201](https://github.com/getsentry/sentry-infra-tools/pull/201)

## 1.25.2

### New Features ✨

- Break YAML anchor shared references when loading service values by @shashjar in [#200](https://github.com/getsentry/sentry-infra-tools/pull/200)

## 1.25.1

### Bug Fixes 🐛

- `--no-bg-swap` option breaking blue-green flag in values by @gi0baro in [#198](https://github.com/getsentry/sentry-infra-tools/pull/198)

### Internal Changes 🔧

- (release) Switch from action-prepare-release to Craft by @BYK in [#191](https://github.com/getsentry/sentry-infra-tools/pull/191)
- Use `pull_request_target` for changelog preview by @BYK in [#196](https://github.com/getsentry/sentry-infra-tools/pull/196)

## 1.25.0

- Add --update-existing flag to secrets command by @oioki in [#194](https://github.com/getsentry/sentry-infra-tools/pull/194)

## 1.24.0

- Introduce sentry-kube external rendering macro by @fpacifici in [#192](https://github.com/getsentry/sentry-infra-tools/pull/192)

## 1.23.0

### New Features ✨

- (helm) Add hooks and blue-green swap options, add delete cmd by @gi0baro in [#189](https://github.com/getsentry/sentry-infra-tools/pull/189)

## 1.22.0

### Build / dependencies / internal 🔧

#### Audit

- Return list_resources label selector by @dmajere in [#185](https://github.com/getsentry/sentry-infra-tools/pull/185)
- Move audit kube functions to libsentrykube by @dmajere in [#184](https://github.com/getsentry/sentry-infra-tools/pull/184)

#### Other

- (cli) Minor code movement around sentry_kube/cli by @dmajere in [#183](https://github.com/getsentry/sentry-infra-tools/pull/183)
- (diff) Some attempt to refactor diff command code. by @dmajere in [#186](https://github.com/getsentry/sentry-infra-tools/pull/186)

### Other

- Update IAP service macro to remove useless loadbalancer by @BojanOro in [#188](https://github.com/getsentry/sentry-infra-tools/pull/188)

## 1.21.0

- (chore): remove customer_name comparison for pod template selection by @mwarkentin in [#182](https://github.com/getsentry/sentry-infra-tools/pull/182)
- change(audit): Redesign audit tool in sentry-kube by @dmajere in [#177](https://github.com/getsentry/sentry-infra-tools/pull/177)

## 1.20.3

- fix(include_raw): add YAML file separator to end of included template by @bmckerry in [#181](https://github.com/getsentry/sentry-infra-tools/pull/181)
- fix(apply): If soak-only is specified canary_applied never gets set by @rgibert in [#180](https://github.com/getsentry/sentry-infra-tools/pull/180)

## 1.20.2

- fix(apply): Fix canary applies exit early by @rgibert in [#179](https://github.com/getsentry/sentry-infra-tools/pull/179)

## 1.20.1

### Various fixes & improvements

- Adds PodDisruptionBudget to audit. (#176) by @ellisonmarks

## 1.20.0

### Various fixes & improvements

- Adds sidecar init container for pgbouncer (#174) by @ellisonmarks

## 1.19.0

### Various fixes & improvements

- Multi-thread the k8s materialization step (#173) by @BojanOro

## 1.18.0

### Various fixes & improvements

- feat(helm): add rollback cmd wrappers (#172) by @gi0baro
- release: 1.17.4 (c76ae275) by @getsentry-bot

## 1.17.4

- No documented changes.

## 1.17.3

### Various fixes & improvements

- fix: Add namespace to yaml sorting (#170) by @rgibert

## 1.17.2

### Various fixes & improvements

- fix: add sorting logic to fix over-materialization (#169) by @rgibert

## 1.17.1

### Various fixes & improvements

- feat: add include_raw jinja global (#168) by @bmckerry

## 1.17.0

### Various fixes & improvements

- feat: break out rendered files per resource for better diffs (#101) by @rgibert

## 1.16.2

### Various fixes & improvements

- Prevents --context from falling after the "--". (#167) by @ellisonmarks

## 1.16.1

### Various fixes & improvements

- (fix): add context after cmd (#166) by @mwarkentin

## 1.16.0

### Various fixes & improvements

- Fixes run-pod default deployment for SaaS. (#165) by @ellisonmarks
- feat(debug): Add commandline flag to start debug container priviledged (#164) by @Dav1dde

## 1.15.10

### Various fixes & improvements

- chore: Update default ST deployment (#163) by @rgibert

## 1.15.9

### Various fixes & improvements

- chore(helm): return proper exit codes on apply (#162) by @gi0baro

## 1.15.8

### Various fixes & improvements

- this fixes drift detection with the help of claude code (#161) by @kneeyo1

## 1.15.7

### Various fixes & improvements

- fix(detect-drift): Don't exit when running diff from detect-drift (#160) by @rgibert

## 1.15.6

### Various fixes & improvements

- Adds daemonset, ClusterRole and ClusterRoleBinding to the audit script. (#159) by @ellisonmarks

## 1.15.5

### Various fixes & improvements

- fix(diff): Allow drift detection to force diff to exit 0 (#158) by @rgibert

## 1.15.4

### Various fixes & improvements

- fix: merge arguments passed in Helm functions (#157) by @gi0baro

## 1.15.3

### Various fixes & improvements

- merge config for helm contexts (#156) by @keeakita
- Fixes audit to account for ST getsentry service name. (#155) by @ellisonmarks
- chore: diff should exit non-zero when a diff is present (#150) by @rgibert

## 1.15.2

- No documented changes.

## 1.14.1

### Various fixes & improvements

- remove debug log (#153) by @keeakita
- values_for -> values_of (#153) by @keeakita
- fix loading values with external=True (#153) by @keeakita

## 1.15.0

### Various fixes & improvements

- (fix): add $DEPLOYMENT_IMAGE parsing to statefulset image extension (#152) by @mwarkentin
- chore: remove insecure macros or their insecure variants (#149) by @oioki
- Adds Role, Rolebinding and ScaledObject to audit. (#151) by @ellisonmarks

## 1.14.0

### Various fixes & improvements

- unit tests (#145) by @keeakita
- plumb merge config through (#145) by @keeakita
- helper method, classdoc (#145) by @keeakita
- add merge config scaffolding (#145) by @keeakita

## 1.13.0

### Various fixes & improvements

- fix: set security_hardened=True by default (#148) by @oioki
- fix(debug): Filter duplicated mount paths (#147) by @Dav1dde

## 1.12.0

### Various fixes & improvements

- feat: add helm namespace filter (#146) by @gi0baro

## 1.11.1

### Various fixes & improvements

- fix: Pass back region_name when using alias so lookups always work (#143) by @rgibert
- fix: helm `get_remote_app_version` (#144) by @gi0baro

## 1.11.0

### Various fixes & improvements

- PRODENG-227: handle unknown services (#141) by @mwarkentin
- feat(sentry-kube): add `debug` subcommand (#137) by @oioki

## 1.10.0

### Various fixes & improvements

- PRODENG-227: add sentry-kube get-image cmd (#140) by @mwarkentin
- feat: Allow setting an override image SHA from the CLI for applies (#139) by @rgibert

## 1.9.1

### Various fixes & improvements

- fix(kafkactl): add missing no_security_context=False (#138) by @oioki

## 1.9.0

### Various fixes & improvements

- feat: add helm release strategies (#125) by @gi0baro
- feat(run-pod): add `--no-security-context` option (#136) by @oioki

## 1.8.1

### Various fixes & improvements

- fix(drift): Format code to linear markdown formatting (#135) by @nikhars

## 1.8.0

### Various fixes & improvements

- feat: add `md5` jinja filter (#134) by @oioki

## 1.7.0

### Various fixes & improvements

- PRODENG-159: add service-level feature flag for simplified jinja whitespace handling (#131) by @mwarkentin

## 1.6.0

### Various fixes & improvements

- feat(k8s): security hardening of geoip and pgbouncer sidecar (#133) by @oioki
- chore(pgbouncer): use auth unconditionally (#132) by @oioki

## 1.5.0

### Various fixes & improvements

- add support for multi-level dicts to getval (#129) by @mwarkentin
- fix(config): Aliases aren't used every where (#128) by @rgibert
- (test): fix test_lint failures (#130) by @mwarkentin

## 1.4.0

### Various fixes & improvements

- feat: Support skipping validating regions (#127) by @rgibert
- feat: support region aliases (#124) by @rgibert
- fixed mypy issue (#122) by @ghengiskhanh
- fixed method return call for precommit hook (#122) by @ghengiskhanh
- [pre-commit.ci] auto fixes from pre-commit.com hooks (#122) by @ghengiskhanh
- [pre-commit.ci] auto fixes from pre-commit.com hooks (#122) by @ghengiskhanh
- [pre-commit.ci] auto fixes from pre-commit.com hooks (#122) by @ghengiskhanh
- fixed mypy issues (#122) by @ghengiskhanh
- [pre-commit.ci] auto fixes from pre-commit.com hooks (#122) by @ghengiskhanh
- Customer is now added to the issue; updated globals (#122) by @ghengiskhanh
- added Linear integraiton for Drift tickets and swapped it in instead of jira (#122) by @ghengiskhanh
- [pre-commit.ci] pre-commit autoupdate (#116) by @pre-commit-ci
- improve error messages on missing jinja include (#121) by @keeakita

## 1.3.2

### Various fixes & improvements

- feat(secrets): add `--copy-entry` mode (#119) by @oioki
- feat: universal secrets (#120) by @oioki

## 1.3.1

### Various fixes & improvements

- fix: helm with OCI repos (#118) by @gi0baro

## 1.3.0

- No documented changes.

## 1.2.3

### Various fixes & improvements

- chore(docs): Add note about determining new versions (#117) by @rgibert
- [pre-commit.ci] auto fixes from pre-commit.com hooks (#114) by @victoria-yining-huang
- add combine default values files (#114) by @victoria-yining-huang
- sentry-kube pg: support optional namespace via / (#110) by @oioki
- [pre-commit.ci] pre-commit autoupdate (#113) by @pre-commit-ci
- [pre-commit.ci] pre-commit autoupdate (#94) by @pre-commit-ci
- Revert "chore: Add config defaults" (#111) by @rgibert

## 1.2.2

### Various fixes & improvements

- cleanup: remove unused commands (#108) by @bmckerry

## 1.2.1

### Various fixes & improvements

- chore: Add config defaults (#65) by @rgibert

## 1.2.0

### Various fixes & improvements

- chore: Add support for us region to replace saas (#60) by @rgibert

## 1.1.3

### Various fixes & improvements

- feat(kubectl): remove old private DNS connection to clusters (#109) by @bmckerry

## 1.1.2

### Various fixes & improvements

- fix(readme): update install info (#107) by @bmckerry

## 1.1.1

### Various fixes & improvements

- Minor helm enhancements (#106) by @gi0baro

## 1.1.0

### Various fixes & improvements

- feat(helm): add reversemap support (#105) by @gi0baro

## 1.0.0

### Various fixes & improvements

- Merge pull request #104 from getsentry/gi0baro/helm (#104) by @gi0baro

## 0.0.37

### Various fixes & improvements

- fix: Support .yaml.j2 extensions for templates (#102) by @rgibert

## 0.0.36

### Various fixes & improvements

- ref: use set instead of [] for get_regions (#98) by @rgibert
- feat: Support get-regions filtering by service (#97) by @rgibert

## 0.0.35

### Various fixes & improvements

- change: Add get-var macro (#95) by @dmajere

## 0.0.34

### Various fixes & improvements

- Fix audit script listing CRDs. (#92) by @ellisonmarks
- [pre-commit.ci] pre-commit autoupdate (#89) by @pre-commit-ci
- chore(render_services): Add debug flag for investigating issues (#90) by @rgibert
- clean up ops assistant message (#88) by @mwarkentin
- change: Make docker container buildable (#87) by @dmajere
- [pre-commit.ci] pre-commit autoupdate (#85) by @pre-commit-ci
- Add release instructions (#84) by @mwarkentin

## 0.0.33

### Various fixes & improvements

- Increase default kube api timeout (#83) by @mwarkentin
- feat(render-services): Add an option to render services fast (#82) by @Dav1dde

## 0.0.32

### Various fixes & improvements

- Updates deprecated upload artifact workflow. (#81) by @ellisonmarks
- change: allow kube api calls timeout overrides in ext.py (#80) by @dmajere
- feat(iptables): use latest tag from Artifact Registry (#79) by @oioki
- chore: cleanup `vault` subcommand (#78) by @oioki

## 0.0.31

### Various fixes & improvements

- fix(kube): Ignore empty override files (#76) by @Dav1dde

## 0.0.30

### Various fixes & improvements

- chore: Remove unused EB test code (#75) by @rgibert
- chore: Remove ephemeral bastion code (#67) by @rgibert

## 0.0.29

### Various fixes & improvements

- Removes the region and zone parameters from the ssh command. (#74) by @ellisonmarks

## 0.0.28

### Various fixes & improvements

- detect dns endpoint and skip port forwarding (#72) by @mwarkentin

## 0.0.27

### Various fixes & improvements

- INC-984: allow diff/apply to spawn jobs (#70) by @bmckerry

## 0.0.26

### Various fixes & improvements

- fix(libsentrykube): prevent accidental mapping of group dir name (#68) by @Litarnus

## 0.0.25

### Various fixes & improvements

- feat: Allow additional locals to md5template (#69) by @untitaker

## 0.0.24

### Various fixes & improvements

- fix(libsentrykube): apply name conversion in the entire config tree (#66) by @Litarnus

## 0.0.23

### Various fixes & improvements

- feat(sentrykube): introduce additional possibilities to override config (#63) by @Litarnus

## 0.0.22

### Various fixes & improvements

- chore: Print cluster when using apply/run_job (#64) by @rgibert
- feat(pg): create k8s secrets if they do not exist (#39) by @oioki
- fix: --quiet should mute DD echos (#48) by @rgibert

## 0.0.21

### Various fixes & improvements

- Move out the callback (#58) by @brian-lou

## 0.0.20

### Various fixes & improvements

- chore(service-registry): Add python package import solution (#56) by @brian-lou

## 0.0.19

### Various fixes & improvements

- Use own jsonpatch implementation (#55) by @brian-lou
- Add the gcloud CLI to the devenev setup (#57) by @fpacifici
- Wire up patches into sentry-kube quickpatch (#52) by @fpacifici
- [pre-commit.ci] pre-commit autoupdate (#54) by @pre-commit-ci
- feat(git): Allow git operations (#50) by @nikhars

## 0.0.18

### Various fixes & improvements

- feat(quickpatch): Add apply patch module (#46) by @brian-lou
- Introduce an added override file to be managed by tools (#49) by @fpacifici

## 0.0.17

### Various fixes & improvements

- Add quickpatch tool scaffolding (#45) by @fpacifici

## 0.0.16

### Various fixes & improvements

- Update min Python version and sentry-jsonnet dependency version (#44) by @brian-lou
- [pre-commit.ci] pre-commit autoupdate (#43) by @pre-commit-ci
- chore(formatting): Fix formatting of all code (#42) by @nikhars

## 0.0.15

### Various fixes & improvements

- feat: Initial support for alternative kubectls (#40) by @rgibert

## 0.0.14

### Various fixes & improvements

- fix(service-registry): Use the correct path to find JSON file (#41) by @nikhars

## 0.0.13

### Various fixes & improvements

- fix: add missing __init__.py for kubectl (#38) by @bmckerry
- fix(service_registry): Dynamic detection of path (#33) by @nikhars
- feat(devenv): Use devenv for setup (#36) by @nikhars
- chore(readme): sentry-infra-tools in editable mode (#34) by @nikhars

## 0.0.12

### Various fixes & improvements

- fix(diff): Expose important-diffs-only (#37) by @nikhars

## 0.0.11

### Various fixes & improvements

- Sync till 134da6c507d2ee342575762cb3e47cc25b898767 (#35) by @nikhars

## 0.0.10

### Various fixes & improvements

- chore(sync): Sync changes till a864cafd6a4771434bab51c79b7773877c8342d7 (#32) by @nikhars

## 0.0.9

### Various fixes & improvements

- chore(sync): Sync with changes till sha b65df3da50166daec95facef9ca44d8ebfed525 (#31) by @nikhars
- Install all dependencies (#30) by @nikhars
- Fix the dependencies (#30) by @nikhars
- fix (#30) by @nikhars
- ignore dist directory (#30) by @nikhars
- fix the dependencies (#30) by @nikhars
- Sync upto sha 493ddf7e9b5ed3a5e5ee8233ea3fd330c3bb3c7 (#27) by @nikhars
- Remove sentry kafka schemas dependency (#29) by @nikhars
- Remove it from setup.py (#29) by @nikhars
- Remove generate topic data (#29) by @nikhars
- WIP (#30) by @nikhars
- chore(sync): Sync with changes on ops repo (#27) by @nikhars

## 0.0.8

### Various fixes & improvements

- fix(materialize): Take root directory as argument (#26) by @nikhars
- Add typing to packages (#25) by @nikhars

## 0.0.7

### Various fixes & improvements

- Bring back requirements.in files (#23) by @nikhars
- Revert "Remove .in files with dependencies" (#23) by @nikhars
- Fix make target (#24) by @nikhars
- Fix make command (#24) by @nikhars
- Use make command in GHA (#24) by @nikhars
- Add sentry pypi for dev requirements (#23) by @nikhars
- Remove pyright (#23) by @nikhars
- Revert "Does removing pyright still work" (#24) by @nikhars
- Does removing pyright still work (#24) by @nikhars
- Remove mypy from k8s folder (#24) by @nikhars
- More fixes to GHA (#24) by @nikhars
- Fix makefile target (#24) by @nikhars
- fix(mypy): Add mypy github action (#24) by @nikhars
- Add requirements file to make target (#23) by @nikhars
- Remove comments from requirements file (#23) by @nikhars
- Remove .in files with dependencies (#23) by @nikhars
- Add build to gitignore (#22) by @nikhars
- Remove build directory (#22) by @nikhars
- chore(requirements): Add sentry pypi index url (#23) by @nikhars

## 0.0.6

### Various fixes & improvements

- chore(requirements): Fix dependencies based on sentry pypi (#21) by @nikhars

## 0.0.5

### Various fixes & improvements

- chore(review): Add CODEOWNERS (#20) by @nikhars
- fix(python): Reduce minimum python version required to 3.10 (#19) by @nikhars

## 0.0.4

### Various fixes & improvements

- fix(keys): Remove default datadog key (#18) by @nikhars
- release: 0.0.2 (#17) by @nikhars
- fix(craft): Remove unnecessary fields (#16) by @nikhars
- fix(release): Add changelog file for release process to work (#14) by @nikhars

## 0.0.2

### Various fixes & improvements

- fix(craft): Remove unnecessary fields (#16) by @nikhars
- fix(release): Add changelog file for release process to work (#14) by @nikhars

## 2024-09-09

- Merge pull request #13 from getsentry/nikhars/feat/bump-version-script (81dc0b1)
## 2024-09-09

- Merge pull request #12 from getsentry/nikhars/feat/craft-add-statusprovider (37efab4)
## 2024-09-09

- feat(release): Add bump version script to automate version updates (44444e7)
## 2024-09-09

- fix(craft): Add more metadata to check if release is successful (a998e1a)
## 2024-09-09

- Merge pull request #11 from getsentry/nikhars/feat/add-craft (cbc9ab0)
## 2024-09-09

- feat(craft): Add craft for releasing the package (30db5e9)
## 2024-09-09

- Merge pull request #10 from getsentry/nikhars/feat/build-and-release (1d5f684)
## 2024-09-09

- feat(release): Build and release (acede8d)
## 2024-09-09

- Merge pull request #9 from getsentry/nikhars/feat/make-package (bfe27ff)
## 2024-09-05

- add libsentrykube macros (dde0712)
## 2024-09-05

- Move libsenrtrykube one level up (fa05072)
## 2024-09-05

- partial fix to setup.py (acd66ec)
## 2024-09-04

- Merge pull request #8 from getsentry/nikhars/feat/sentry-kube-ci.yaml (4c3891e)
## 2024-09-04

- Merge branch 'main' into nikhars/feat/sentry-kube-ci.yaml (029654e)
## 2024-09-04

- Fix command (96d3592)
## 2024-09-04

- feat(gh): Add gha to run tests (8e409cc)
## 2024-09-04

- Merge pull request #7 from getsentry/nikhars/feat/default-config (4699ec8)
## 2024-09-04

- feat(tests): Make all existing tests pass (869feb7)
## 2024-09-04

- Merge pull request #6 from getsentry/nikhars/feat/sync-with-c292a414d8ca1cb5c3137b36c54fc03f9ab8b105 (ebeaab9)
## 2024-09-04

- chore: Apply diff between sha 1122b46cc4566cd755d1475511807e9334fd04f9 and c292a414d8ca1cb5c3137b36c54fc03f9ab8b105 (7051f7d)
## 2024-09-03

- Merge pull request #4 from getsentry/nikhars/feat/venv-setup (a9cfe7b)
## 2024-09-03

- Fix pre commit hook (f16256d)
## 2024-09-03

- Merge pull request #3 from getsentry/nikhars/feat/pin-python-version (7b6c530)
## 2024-09-03

- Pin python version to 3.11.9 (09767fe)
## 2024-09-03

- Merge pull request #2 from getsentry/nikhars/feat/secret-scanner-delete (ab24934)
## 2024-09-03

- Remove local secret scanning (41fa35b)
## 2024-09-03

- Merge pull request #1 from getsentry/nikhars/feat/secret-scanner (41459de)
## 2024-09-03

- Add secret scanning (7b94c49)
## 2024-08-29

- Initial commit (4d789b0)
