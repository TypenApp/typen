"""
Domain vocabulary packs.

Each pack is a set of ordinary specialist words (accepted as correctly spelt and used for
suggestions while the pack is on), names with fixed casing (brands, products, acronyms,
people and places) and a few direct typo fixes.

Casing entries are declared compactly:

* `titles`   - capitalised names: "Kubernetes", "Lagos", "Chukwuemeka";
* `mixed`    - mixed-case brands: "GitHub", "PyTorch", "InDesign";
* `acronyms` - all-caps: "GDPR", "NHS", "WAEC".

A name that is also an everyday English word ("signal", "slack", "discord", "grace") is never
given forced casing: the pipeline passes an `is_common_word` predicate and such entries are
stored as *ambiguous* proper nouns, which the engine only capitalises when the context says
it is a name. That keeps "the signal was weak" lowercase while "message me on Signal" works.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from typen.intelligence.schema import CasingFlag

PACK_VERSION = "3.0.0"
WORD_FREQ = -5.8


@dataclass(frozen=True)
class PackSpec:
    pack_id: str
    name: str
    description: str
    words: str
    titles: str = ""
    mixed: str = ""
    acronyms: str = ""
    typos: dict[str, str] = field(default_factory=dict)
    # Titles are people/places (proper nouns) rather than brands.
    titles_are_names: bool = False


def _w(text: str) -> list[str]:
    return [t for t in text.split() if t]


PROGRAMMING = PackSpec(
    "programming",
    "Programming & DevOps",
    "Cloud-native, languages, frameworks, CLI tooling, and engineering terminology.",
    words="""
    idempotency idempotent microservice microservices serialization deserialization serialisation
    deserialisation containerization containerisation orchestration observability telemetry
    multithreading multiprocessing concurrency parallelism memoization memoisation virtualization
    virtualisation hypervisor serverless monorepo monorepos polyrepo middleware backpressure
    refactoring refactor refactored refactors transpiler transpile transpiled bundler bundlers linter
    linters linting formatter tree-shaking hydration rehydration webhook webhooks websocket websockets
    protobuf zero-trust sandboxing sandboxed vectorization vectorisation quantization quantisation
    embeddings tokenizer tokenizers tokenization fine-tuning fine-tuned inference latency throughput
    sharding sharded replication failover quorum consensus raft paxos pandas tailwind cursor
    async await asynchronous synchronous callback callbacks promise promises coroutine coroutines
    goroutine goroutines mutex mutexes semaphore semaphores deadlock deadlocks livelock spinlock
    threadpool runtime runtimes compiler compilers interpreter bytecode opcode opcodes assembler
    linker linking debugger debugging breakpoint breakpoints stacktrace traceback backtrace
    namespace namespaces enum enums struct structs tuple tuples iterable iterator iterators
    generator generators decorator decorators closure closures lambda lambdas getter getters setter
    setters accessor accessors constructor constructors destructor destructors polymorphism
    polymorphic encapsulation inheritance mixin mixins monad monads functor functors immutable
    immutability mutable mutability nullable nullability boolean booleans integer integers
    float floats bitwise bitmask bitmasks endianness hexadecimal unicode utf-8 ascii codec codecs
    regex regexes lexer lexers parser parsers tokenize tokenized tokenizing stdin stdout stderr
    subprocess subprocesses daemon daemons cron crontab cronjob cronjobs systemd init chmod chown
    sudo symlink symlinks filesystem filesystems inode inodes localhost hostname hostnames subnet
    subnets netmask gateway proxy proxies reverse-proxy dns ipv4 ipv6 tcp udp http https tls ssl
    handshake keepalive cors csrf xss sql nosql orm orms schema schemas migration migrations
    upsert upserts transactional rollback rollbacks idempotence denormalized denormalization
    normalization indexing reindex reindexing pagination paginate paginated cursor-based
    cache caching cached cache-control memcached ttl eviction invalidation stale-while-revalidate
    cdn cdns edge-function load-balancer autoscaling autoscaler horizontal vertical scalability
    availability durability consistency eventual partition partitioning replica replicas
    leader follower heartbeat heartbeats healthcheck healthchecks liveness readiness probe probes
    deployment deployments rollout rollouts canary blue-green feature-flag feature-flags
    toggles changelog changelogs semver versioning prerelease hotfix hotfixes bugfix bugfixes
    backport backports cherry-pick rebase rebasing squash squashed upstream downstream codebase
    codebases repo repos gitignore dotfile dotfiles diff diffs patchset commit commits committer
    branch branches merge merges mergeable pull-request pull-requests code-review reviewer reviewers
    ci cd pipeline pipelines workflow workflows runner runners artifact artifacts buildpack
    dockerfile dockerfiles container containers containerized image images registry registries
    helm kubectl minikube pod pods sidecar sidecars ingress egress daemonset statefulset
    configmap configmaps namespace-scoped manifest manifests yaml toml json jsonl csv xml html css
    scss sass less postcss autoprefixer minify minified minification uglify obfuscate obfuscated
    obfuscation sourcemap sourcemaps polyfill polyfills shim shims transpilation esm commonjs
    modules dependency dependencies devdependencies lockfile lockfiles vendoring vendored
    package packages packaging wheel wheels virtualenv venv pipenv conda pip pnpm npm npx yarn
    deno bun cargo crate crates rustup rustc clippy gofmt golang pytest unittest mocha jest vitest
    cypress playwright selenium puppeteer e2e integration-test unit-test snapshot snapshots
    fixture fixtures mock mocks mocking stub stubs spy spies flaky flakiness coverage benchmark
    benchmarks benchmarking profiler profiling flamegraph flamegraphs heap stack overflow
    underflow segfault segfaults null-pointer dereference dereferencing pointer pointers
    allocator allocation deallocation garbage-collection garbage-collector refcount refcounting
    borrow-checker lifetime lifetimes trait traits generics generic templated template templates
    macro macros preprocessor header headers include includes stdlib frontend backend fullstack
    full-stack devops devsecops sre on-call oncall pager runbook runbooks postmortem postmortems
    incident incidents uptime downtime sla slo slos sli slis outage outages alerting dashboards
    tracing traces span spans metric metrics log logs logging logger loggers structured-logging
    opentelemetry prometheus grafana kibana elasticsearch logstash fluentd jaeger zipkin
    api apis sdk sdks cli clis gui tui repl ide ides lsp intellisense autocomplete autocompletion
    keybinding keybindings plugin plugins extension extensions addon addons theme themes
    accessibility a11y i18n l10n localization localisation internationalization rtl ltr
    responsive breakpoint viewport flexbox grid-template media-query dark-mode
    component components props stateful stateless hook hooks reducer reducers selector selectors
    middleware router routing routes endpoint endpoints handler handlers controller controllers
    serializer serializers validator validators payload payloads request requests response
    responses header-only multipart form-data querystring query queries mutation mutations
    subscription subscriptions resolver resolvers schema-first codegen boilerplate scaffold
    scaffolding scaffolded cli-tool shebang hashbang posix unix linux macos windows wsl
    powershell bash zsh fish shellscript tmux ssh scp rsync sftp curl wget grep sed awk jq
    llm llms rag agentic embedding vector vectors transformer transformers attention
    backpropagation gradient gradients optimizer optimizers epoch epochs hyperparameter
    hyperparameters overfitting underfitting regularization dropout softmax relu sigmoid
    tensor tensors dataset datasets dataloader preprocessing augmentation inference-time
    checkpoint checkpoints finetune finetuning lora qlora gguf onnx tokenisation prompt prompts
    jailbreak hallucination hallucinations
    """,
    titles="""
    Kubernetes Redis Supabase Vercel Netlify Cloudflare Anthropic Claude Nvidia Bitbucket Docker
    Terraform Ansible Svelte Neovim Raycast Nuitka Kotlin Scala Haskell Clojure Erlang Elixir Rust
    Golang Ruby Rails Django Flask Laravel Symfony Angular Vue Nuxt Remix Astro Vite Webpack Rollup
    Parcel Babel Prettier Jenkins Bazel Gradle Maven Heroku Render Fly Railway Firebase Prisma
    Drizzle Sequelize Mongoose Kafka RabbitMQ Celery Airflow Dagster Prefect Spark Hadoop Hive
    Presto Trino Snowflake Databricks Postgres Cassandra Couchbase Neo4j Elasticsearch Kibana
    Grafana Prometheus Datadog Sentry Splunk Nginx Apache Caddy Traefik Envoy Istio Linkerd Consul
    Vault Nomad Packer Vagrant Pulumi Chef Puppet Jupyter Matplotlib Seaborn Keras Scikit Hugging
    Ollama Mistral Llama Gemini Qwen Copilot Cursor Zed Ubuntu Debian Fedora Alpine Arch Gentoo
    Kali Homebrew Chocolatey Winget Xcode Swift Dart Flutter Electron Tauri Qt Unity Godot Unreal
    Ktor Spring Quarkus Micronaut Deno Bun Express Fastify Koa Hapi Nest Strapi Contentful Sanity
    Algolia Meilisearch Typesense Twilio Sendgrid Postmark Mailgun Auth0 Okta Clerk Stytch Plaid
    Stripe Paddle Lemonsqueezy Shopify Wix Squarespace Webflow Bubble Retool Zapier Appwrite
    Pocketbase Hasura Apollo Relay Tanstack Zustand Redux Recoil Jotai MobX Immer Lodash Ramda
    Axios Storybook Chromatic Figma Postman Insomnia Swagger Kong Tyk Linode Hetzner Vultr
    DigitalOcean Azure Bedrock Lambda Fargate Kinesis Dynamo Aurora Athena Glue Redshift BigQuery
    Looker Tableau Metabase Superset Mixpanel Amplitude Segment Heap PostHog Hotjar LaunchDarkly
    Unleash Flagsmith Turborepo Nx Lerna Changesets Renovate Dependabot Snyk Trivy SonarQube
    """,
    mixed="""
    PyTorch TensorFlow FastAPI NumPy SciPy GraphQL TypeScript JavaScript PostgreSQL MySQL MongoDB
    SQLite OpenAI ChatGPT DeepMind GitHub GitLab NextJS NodeJS ReactJS VSCode IntelliJ PyCharm
    PySide PyQt CoffeeScript WebAssembly WebGL WebGPU WebRTC OAuth gRPC MariaDB DynamoDB CockroachDB
    ClickHouse DuckDB TimescaleDB InfluxDB OpenSearch RabbitMQ ZeroMQ NATS FreeBSD OpenBSD macOS iOS
    iPadOS watchOS tvOS visionOS AppKit UIKit SwiftUI CocoaPods JetBrains WebStorm PhpStorm GoLand
    CLion RubyMine DataGrip ESLint TSLint PostCSS LangChain LlamaIndex HuggingFace OpenTelemetry
    CircleCI TravisCI AppVeyor BuildKite GitOps DevOps DevSecOps MLOps FinOps JupyterLab GitKraken
    SourceTree TortoiseGit CloudFront CloudWatch CloudFormation ElastiCache OpenShift SageMaker
    DeepSeek LeetCode HackerRank StackOverflow NoSQL PowerShell JavaFX SolidJS SvelteKit NestJS
    TailwindCSS ShadCN RxJS jQuery iCloud
    """,
    acronyms="""
    SSR CSR ISR RESTful OIDC PKCE JWT SAML RBAC ABAC API SDK CLI IDE GUI CRUD ORM SQL JSON YAML
    TOML HTML CSS XML HTTP HTTPS TCP UDP DNS CDN VPN VPC SSH TLS SSL CORS CSRF XSS SSO MFA OTP
    AWS GCP JVM CLR LLVM GCC WASM CUDA GPU CPU TPU RAM SSD NVMe UUID GUID URL URI REST RPC MQTT
    AMQP SMTP IMAP LDAP SCIM SOAP WSDL CI CD SRE SLA SLO SLI MTTR RPO RTO OKR LLM RAG NLP
    """,
    typos={
        "kubernets": "Kubernetes",
        "kuberentes": "Kubernetes",
        "idempotant": "idempotent",
        "asyncronous": "asynchronous",
        "asynchornous": "asynchronous",
        "syncronous": "synchronous",
        "suapbase": "Supabase",
        "supabse": "Supabase",
        "anthrpic": "Anthropic",
        "postgressql": "PostgreSQL",
        "postgress": "Postgres",
        "typescipt": "TypeScript",
        "javascipt": "JavaScript",
        "javasript": "JavaScript",
        "cloudflair": "Cloudflare",
        "dependecy": "dependency",
        "dependancy": "dependency",
        "dependancies": "dependencies",
        "enviroment": "environment",
        "enviroments": "environments",
        "paramter": "parameter",
        "paramters": "parameters",
        "fucntion": "function",
        "funtion": "function",
        "retrun": "return",
        "databse": "database",
        "deployement": "deployment",
        "pyhton": "Python",
        "pytohn": "Python",
        "dockre": "Docker",
        "githbu": "GitHub",
        "middlware": "middleware",
        "serilization": "serialization",
        "concurency": "concurrency",
        "authentification": "authentication",
        "authetication": "authentication",
        "repositiory": "repository",
        "respository": "repository",
    },
)

MEDICINE = PackSpec(
    "medicine",
    "Medicine & Clinical",
    "Anatomy, pharmacology, pathology, diagnostics, and clinical nomenclature.",
    words="""
    cardiovascular hypertension hypotension pathophysiology pharmacokinetics pharmacodynamics
    arrhythmia arrhythmias tachycardia bradycardia atherosclerosis arteriosclerosis cardiomyopathy
    myocardial infarction ischemia ischaemia ischemic ischaemic thrombosis thrombus embolism
    embolus prophylaxis prophylactic contraindication contraindications contraindicated
    comorbidity comorbidities etiology aetiology epidemiology epidemiological oncology oncologist
    immunotherapy hematology haematology endocrinology neurology gastroenterology nephrology
    pulmonology rheumatology dermatology ophthalmology otolaryngology anesthesiology anaesthesiology
    radiology pathology biopsies biopsy intubation intubated extubation resuscitation defibrillation
    defibrillator analgesic analgesics antipyretic antibiotic antibiotics corticosteroid
    corticosteroids immunosuppressant immunosuppressants anticoagulant anticoagulants
    bioavailability half-life
    abdomen abdominal anterior posterior lateral medial proximal distal superior inferior dorsal
    ventral cranial caudal sagittal coronal transverse bilateral unilateral contralateral
    ipsilateral subcutaneous intramuscular intravenous intradermal sublingual transdermal
    intrathecal epidural parenteral enteral oral topical inhaled nebulised nebulized nebuliser
    nebulizer cannula cannulation catheter catheterisation catheterization stent stenting
    angioplasty angiogram angiography echocardiogram echocardiography electrocardiogram
    electroencephalogram ultrasound sonography tomography fluoroscopy mammogram mammography
    endoscopy colonoscopy bronchoscopy laparoscopy laparoscopic arthroscopy cystoscopy
    appendectomy appendicectomy cholecystectomy hysterectomy mastectomy tonsillectomy
    tracheostomy colostomy ileostomy laparotomy thoracotomy craniotomy amputation anastomosis
    suture sutures sutured debridement incision excision resection biopsy-proven histology
    histopathology cytology microbiology serology virology immunology pharmacology toxicology
    anaemia anemia leukaemia leukemia lymphoma melanoma carcinoma sarcoma adenocarcinoma
    metastasis metastases metastatic malignant malignancy benign neoplasm neoplasia tumour tumor
    oedema edema diarrhoea diarrhea dyspnoea dyspnea haemorrhage hemorrhage haematoma hematoma
    haemoglobin hemoglobin oesophagus esophagus oesophageal esophageal paediatric pediatric
    paediatrics pediatrics paediatrician pediatrician orthopaedic orthopedic gynaecology gynecology
    obstetrics obstetrician neonatal neonate neonates perinatal antenatal prenatal postnatal
    postpartum caesarean cesarean episiotomy preeclampsia eclampsia gestational trimester
    diabetes diabetic insulin glucose hyperglycaemia hyperglycemia hypoglycaemia hypoglycemia
    ketoacidosis thyroid hypothyroidism hyperthyroidism adrenal pituitary cortisol oestrogen
    estrogen progesterone testosterone hormone hormonal asthma asthmatic bronchitis bronchiolitis
    pneumonia tuberculosis emphysema copd pneumothorax pleural effusion sepsis septic septicaemia
    bacteraemia bacteremia viraemia meningitis encephalitis cellulitis osteomyelitis abscess
    abscesses gangrene necrosis necrotic fibrosis cirrhosis hepatitis pancreatitis appendicitis
    cholecystitis diverticulitis colitis gastritis gastroenteritis peritonitis nephritis
    pyelonephritis cystitis urethritis prostatitis dementia alzheimer's parkinson's epilepsy
    epileptic seizure seizures migraine migraines stroke strokes aneurysm aneurysms haemorrhagic
    hemorrhagic transient ischaemic schizophrenia bipolar depression depressive anxiety psychosis
    psychotic delirium neuropathy neuropathic myopathy sclerosis dystrophy palsy paresis
    paralysis hemiplegia paraplegia quadriplegia tetraplegia ataxia aphasia dysphagia dysarthria
    tinnitus vertigo glaucoma cataract cataracts retinopathy macular conjunctivitis keratitis
    otitis sinusitis rhinitis pharyngitis laryngitis tonsillitis eczema psoriasis dermatitis
    urticaria acne rosacea vitiligo alopecia arthritis osteoarthritis rheumatoid osteoporosis
    gout lupus fibromyalgia tendinitis tendonitis bursitis fracture fractures dislocation
    sprain ligament ligaments cartilage meniscus vertebra vertebrae vertebral lumbar thoracic
    cervical sacral coccyx femur tibia fibula patella humerus radius ulna clavicle scapula
    sternum pelvis pelvic cranium mandible maxilla aorta aortic artery arteries arterial vein
    veins venous capillary capillaries ventricle ventricles ventricular atrium atria atrial
    valve mitral tricuspid pulmonary alveoli alveolar bronchi bronchus trachea larynx pharynx
    diaphragm oesophageal duodenum jejunum ileum colon rectum anus liver hepatic gallbladder
    biliary pancreas pancreatic spleen splenic kidney kidneys renal ureter bladder urethra
    prostate uterus uterine ovary ovaries ovarian cervix testes testicular lymph lymphatic
    tonsils adenoids thymus cerebellum cerebrum cerebral cortex hippocampus hypothalamus
    thalamus brainstem medulla spinal neuron neurons synapse synaptic dopamine serotonin
    noradrenaline norepinephrine adrenaline epinephrine acetylcholine histamine
    paracetamol acetaminophen ibuprofen naproxen aspirin codeine morphine fentanyl oxycodone
    tramadol methadone buprenorphine naloxone diazepam lorazepam midazolam haloperidol
    olanzapine quetiapine risperidone lithium sertraline fluoxetine citalopram escitalopram
    venlafaxine duloxetine mirtazapine amitriptyline gabapentin pregabalin levetiracetam
    phenytoin carbamazepine valproate lamotrigine metformin gliclazide sitagliptin
    empagliflozin dapagliflozin levothyroxine prednisolone prednisone hydrocortisone
    dexamethasone methotrexate azathioprine ciclosporin cyclosporine tacrolimus warfarin
    heparin enoxaparin apixaban rivaroxaban dabigatran clopidogrel ticagrelor atorvastatin
    simvastatin rosuvastatin amlodipine ramipril lisinopril losartan candesartan bisoprolol
    atenolol propranolol furosemide bumetanide spironolactone digoxin amiodarone nitroglycerin
    salbutamol albuterol ipratropium tiotropium budesonide fluticasone montelukast omeprazole
    lansoprazole pantoprazole ranitidine metoclopramide ondansetron loperamide laxative
    laxatives amoxicillin co-amoxiclav flucloxacillin penicillin cephalexin ceftriaxone
    doxycycline clarithromycin azithromycin erythromycin ciprofloxacin levofloxacin
    trimethoprim nitrofurantoin metronidazole vancomycin gentamicin meropenem fluconazole
    aciclovir acyclovir oseltamivir antiretroviral antiviral antifungal antihistamine
    antihistamines antiemetic antiemetics anticonvulsant antidepressant antidepressants
    antipsychotic antipsychotics benzodiazepine benzodiazepines opioid opioids statin statins
    vaccine vaccines vaccination immunisation immunization booster antibody antibodies antigen
    antigens pathogen pathogens bacterium bacteria bacterial viral virus viruses fungal
    microbiome probiotic probiotics prognosis diagnosis diagnoses diagnostic differential
    triage symptomatic asymptomatic acute chronic subacute idiopathic iatrogenic nosocomial
    congenital hereditary genetic palliative hospice outpatient inpatient ambulatory
    discharge referral admission readmission ward wards icu nicu picu theatre theatres
    perioperative preoperative postoperative intraoperative anaesthetic anesthetic anaesthetist
    anesthetist sedation sedated ventilation ventilator oxygenation saturation hypoxia hypoxaemia
    hypoxemia hypercapnia acidosis alkalosis electrolyte electrolytes potassium sodium
    creatinine urea bilirubin albumin troponin d-dimer haematocrit hematocrit platelet platelets
    leukocyte leukocytes lymphocyte lymphocytes neutrophil neutrophils eosinophil
    erythrocyte erythrocytes coagulation clotting fibrinogen dosage dosing titrate titration
    contraindicate tolerability adverse side-effect side-effects pharmacovigilance placebo
    randomised randomized double-blind cohort longitudinal efficacy effectiveness
    """,
    titles="",
    mixed="mRNA HbA1c pH SpO2 COVID-19",
    acronyms="""
    HIPAA NSAID NSAIDs CRISPR EKG ECG EEG MRI CT PET CPR AED ICU NICU PICU COPD GERD GORD IBS
    IBD ADHD PTSD OCD HIV AIDS STI UTI DVT PE MI CVA TIA BMI BP HR RR GCS DNR DNACPR IV IM SC
    PO PRN BID TID QID ENT GI OB GYN NHS FDA EMA MHRA WHO CDC
    """,
    typos={
        "arythmia": "arrhythmia",
        "hypertention": "hypertension",
        "cardiovasular": "cardiovascular",
        "pathophisiology": "pathophysiology",
        "diabeties": "diabetes",
        "neumonia": "pneumonia",
        "pnuemonia": "pneumonia",
        "seizrue": "seizure",
        "perscription": "prescription",
        "prescibe": "prescribe",
        "diarhea": "diarrhea",
        "diarrhoe": "diarrhoea",
        "hemorrage": "hemorrhage",
        "haemorrage": "haemorrhage",
        "ibuprofin": "ibuprofen",
        "paracetemol": "paracetamol",
        "anitbiotic": "antibiotic",
        "antibotic": "antibiotic",
        "symptons": "symptoms",
        "sympton": "symptom",
        "diagnosys": "diagnosis",
        "prognosys": "prognosis",
        "rhuematoid": "rheumatoid",
        "osteoporsis": "osteoporosis",
        "alzheimers": "Alzheimer's",
        "parkinsons": "Parkinson's",
    },
)

LAW = PackSpec(
    "law",
    "Law & Legal Practice",
    "Litigation, contracts, jurisprudence, Latin maxims, and regulatory terms.",
    words="""
    jurisprudence indemnification indemnify indemnity indemnities subpoena subpoenas subpoenaed
    affidavit affidavits fiduciary fiduciaries tortfeasor tortfeasors estoppel promissory
    certiorari mandamus habeas corpus voir dire deposition depositions interrogatories discovery
    adjudicate adjudicated adjudication arbitration arbitrator arbitral mediation mediator
    severability severable majeure liquidated damages injunction injunctions injunctive
    declaratory appellant appellants appellee appellees petitioner petitioners respondent
    respondents plaintiff plaintiffs defendant defendants amicus curiae stare decisis mens rea
    actus reus prima facie res judicata collateral consequential
    claimant claimants complainant counterclaim counterclaims cross-claim pleadings pleading
    motion motions summons writ writs docket dockets litigant litigants litigation litigate
    litigator counsel barrister barristers solicitor solicitors advocate attorney attorneys
    paralegal notary notarised notarized notarisation conveyancing conveyancer probate
    executor executors executrix testator testatrix testamentary intestate intestacy bequest
    bequeath bequeathed legatee legatees beneficiary beneficiaries trustee trustees settlor
    codicil guardianship custodial custody alimony maintenance prenuptial postnuptial
    annulment decree nisi absolute adjournment adjourned remand remanded bail bailiff
    acquittal acquitted conviction convicted sentencing mitigation mitigating aggravating
    exculpatory inculpatory hearsay admissible admissibility inadmissible testimony testimonies
    witness witnesses cross-examination cross-examine perjury contempt sub judice in camera
    ex parte inter partes per curiam obiter dictum dicta ratio decidendi ultra vires intra vires
    bona fide mala fide caveat emptor quantum meruit pro bono pro rata inter alia mutatis
    mutandis de facto de jure ab initio ad hoc sui generis nolo contendere lex loci
    tort torts negligence negligent liability liabilities vicarious strict nuisance trespass
    defamation libel slander libellous libelous misrepresentation fraudulent fraud duress
    coercion undue influence unconscionable rescission rescind rescinded repudiation repudiate
    breach breaches remedy remedies restitution compensatory punitive exemplary nominal
    damages-based specific performance equitable equity estoppel-based laches waiver waive
    waived novation assignment assignee assignor indenture covenant covenants warranty
    warranties representation representations recital recitals whereas hereinafter
    hereunder herein hereto thereof therein thereto heretofore notwithstanding aforementioned
    aforesaid forthwith pursuant inasmuch insofar mutatis lien liens encumbrance encumbrances
    easement easements freehold leasehold lessor lessee landlord tenant tenancy sublet sublease
    covenantor covenantee escrow conveyance deed deeds title-deed mortgagee mortgagor
    foreclosure repossession insolvency bankruptcy liquidation liquidator administrator
    receivership creditor creditors debtor debtors garnishment attachment sequestration
    jurisdiction jurisdictions jurisdictional venue forum non conveniens extradition extradite
    statute statutes statutory legislation legislative enactment enacted promulgate
    promulgated regulation regulations regulatory ordinance bylaw bylaws codified
    codification precedent precedents binding persuasive overrule overruled distinguish
    constitutional constitutionality unconstitutional judicial judiciary justiciable
    magistrate magistrates tribunal tribunals adjudicator ombudsman inquest coroner
    prosecution prosecutor prosecutors prosecutorial indictment indictments indictable
    arraignment arraign plea pleas parole probation probationary recidivism custodial
    compliance noncompliance due diligence disclosure disclosures confidentiality
    non-disclosure non-compete non-solicitation intellectual property copyright copyrights
    trademark trademarks patent patents patentable infringement infringe infringed licence
    license licensor licensee royalty royalties sublicense sublicence antitrust competition
    cartel monopoly merger mergers acquisition acquisitions shareholder shareholders
    articles memorandum incorporation incorporated directorship governance whistleblower
    whistleblowing data-protection privacy consent lawful lawfulness processor controller
    """,
    titles="",
    mixed="",
    acronyms="GDPR CCPA HIPAA DMCA NDA NDAs LLC LLP PLC ADR SRA CPS QC KC JD LLB LLM ECHR ICC",
    typos={
        "subpena": "subpoena",
        "supoena": "subpoena",
        "indemnifcation": "indemnification",
        "afidavit": "affidavit",
        "affadavit": "affidavit",
        "fiduaciary": "fiduciary",
        "fiduciery": "fiduciary",
        "jurisdicton": "jurisdiction",
        "jurisprudance": "jurisprudence",
        "plaintif": "plaintiff",
        "defendent": "defendant",
        "defendents": "defendants",
        "liabilty": "liability",
        "negligance": "negligence",
        "arbitation": "arbitration",
        "aquittal": "acquittal",
        "perjery": "perjury",
        "precedant": "precedent",
        "statuatory": "statutory",
        "notwithstading": "notwithstanding",
        "hereinafer": "hereinafter",
        "tresspass": "trespass",
        "deposistion": "deposition",
    },
)

FINANCE = PackSpec(
    "finance",
    "Finance & Accounting",
    "Corporate finance, capital markets, IFRS/GAAP accounting, and fintech terms.",
    words="""
    amortization amortisation amortize amortise amortized amortised collateralized
    collateralised reconciliation reconciliations reconcile reconciled chargeback chargebacks
    securitization securitisation underwriting underwriter underwriters arbitrage derivatives
    derivative liquidity solvency insolvent deleveraging leveraged leverage capitalization
    capitalisation depreciation depreciate depreciated accrual accruals accrued ledger ledgers
    actuarial actuary fiduciary dividend dividends yield yields basis points mark-to-market
    tranche tranches subordinated mezzanine syndication syndicated covenant covenants
    receivership restructuring
    accountancy accountant accountants bookkeeping bookkeeper payable payables receivable
    receivables invoice invoices invoicing invoiced remittance remittances disbursement
    disbursements reimbursement reimbursements expenditure expenditures overhead overheads
    opex capex budgeting forecast forecasts forecasting variance variances audit audits
    auditor auditors auditing assurance attestation materiality impairment impairments
    goodwill intangible intangibles tangible write-down write-off write-offs provisioning
    provision provisions contingency contingencies contingent deferred prepayment prepayments
    prepaid accounts balance-sheet income-statement cash-flow equity equities debenture
    debentures bond bonds bondholder bondholders coupon coupons maturity maturities
    treasury treasuries gilt gilts sovereign municipal convertible callable puttable
    swap swaps swaption futures forward forwards option options call put strike premium
    premiums volatility implied hedging hedge hedged hedges hedgers counterparty
    counterparties clearing clearinghouse settlement custodian custodians brokerage broker
    brokers dealer dealers market-maker market-making bid ask spread spreads slippage
    portfolio portfolios diversification diversified allocation rebalancing rebalance
    benchmark benchmarks alpha beta sharpe sortino drawdown drawdowns valuation valuations
    discounting discounted npv irr wacc multiple multiples earnings ebit revenue revenues
    turnover margin margins gross net operating profitability profitable unprofitable
    breakeven break-even burn runway bootstrapped fundraising fundraise venture vc pre-seed
    seed series valuation-cap dilution diluted antidilution cap-table captable vesting
    vested cliff options-pool term-sheet termsheet convertible-note safe-note angel angels
    investor investors limited-partner general-partner carried interest carry hurdle
    waterfall fund funds fund-of-funds hedge-fund private-equity buyout buyouts lbo mbo
    ipo ipos spac spacs listing delisting flotation prospectus underpricing oversubscribed
    bookbuilding lock-up roadshow shareholder stockholder stockholders shares stock stocks
    equity-linked preferred ordinary common-stock treasury-stock buyback buybacks
    repurchase repurchases split splits reverse-split dividend-yield payout retained
    eps p/e pe-ratio price-to-earnings market-cap capitalisation-weighted index indices
    etf etfs mutual unit-trust oeic annuity annuities pension pensions superannuation
    isa isas sipp 401k ira roth endowment trust trusts estate inheritance probate
    taxation taxable deductible deduction deductions allowance allowances exemption
    exemptions withholding vat gst sales-tax excise tariff tariffs customs duty duties
    remuneration payroll salary salaries wages bonus bonuses commission commissions
    inflation deflation disinflation stagflation recession recessionary monetary fiscal
    quantitative easing tightening interest-rate base-rate benchmark-rate libor sofr sonia
    euribor yield-curve inversion inverted bear bull bearish bullish rally correction
    downturn upturn liquidity-crunch default defaults defaulted delinquency delinquent
    credit creditworthiness creditworthy underwriting-standards collateral collateralise
    mortgage mortgages remortgage refinance refinancing loan loans lending lender lenders
    borrower borrowers principal interest apr aer compounding compounded amortising
    microfinance remittance fintech neobank neobanks open-banking payments acquirer issuer
    interchange tokenisation kyc aml cft sanctions screening fraud-detection reconciliations
    blockchain cryptocurrency cryptocurrencies crypto stablecoin stablecoins defi
    tokenomics wallet wallets custody custodial exchange exchanges ledger-based
    """,
    titles="Bloomberg Reuters Nasdaq Barclays Lloyds Santander Revolut Monzo Starling Wise Klarna Plaid Xero Sage Coinbase Binance Kraken Ethereum Bitcoin Solana Vanguard BlackRock Fidelity Schwab Robinhood",
    mixed="CapEx OpEx FinTech PayPal QuickBooks NetSuite FreeAgent JPMorgan HSBC",
    acronyms="EBITDA GAAP IFRS CAGR ROI ROE ROA ROCE NPV IRR WACC EPS ETF ETFs IPO SPAC KYC AML APR AER LIBOR SOFR SONIA FTSE NYSE SEC FCA PRA ECB IMF",
    typos={
        "reconcilation": "reconciliation",
        "ammortization": "amortization",
        "ammortisation": "amortisation",
        "colateralized": "collateralized",
        "colateral": "collateral",
        "liquidty": "liquidity",
        "dividened": "dividend",
        "divident": "dividend",
        "acrual": "accrual",
        "depreciaton": "depreciation",
        "recievable": "receivable",
        "recievables": "receivables",
        "expendature": "expenditure",
        "porfolio": "portfolio",
        "portfollio": "portfolio",
        "valutation": "valuation",
        "arbitarge": "arbitrage",
        "volitility": "volatility",
        "insolvancy": "insolvency",
        "bankrupcy": "bankruptcy",
        "morgage": "mortgage",
        "mortage": "mortgage",
        "invesment": "investment",
        "investmnet": "investment",
    },
)

BUSINESS = PackSpec(
    "business",
    "Business & Operations",
    "Enterprise strategy, project management, procurement, and executive comms.",
    words="""
    deliverable deliverables stakeholder stakeholders onboarding offboarding monetisation
    monetization productization productisation go-to-market omnichannel touchpoint touchpoints
    headcount workstream workstreams churn retention upsell cross-sell pipeline enablement
    alignment synergy synergies procurement notion linear stripe slack zoom confluence
    roadmap roadmaps milestone milestones timeline timelines kickoff kick-off retrospective
    retrospectives retro retros standup standups stand-up sprint sprints backlog backlogs
    scrum kanban agile waterfall prioritisation prioritization prioritise prioritize
    deprioritise deprioritize triage escalation escalations escalate escalated owner owners
    ownership accountability accountable responsible raci bandwidth capacity utilisation
    utilization resourcing allocation forecast forecasting runway budget budgets budgeting
    headwinds tailwinds tradeoff tradeoffs trade-off trade-offs bottleneck bottlenecks
    leverage leveraged scalability scalable scale-up scaleup scale-ups startup startups
    founder founders cofounder co-founder entrepreneur entrepreneurs entrepreneurial intrapreneur
    unicorn unicorns bootstrapped incubator incubators accelerator accelerators pitch pitches
    pitchdeck investor investors fundraising board boardroom chairperson non-executive
    executive executives c-suite leadership managerial management mentorship mentoring
    coaching upskilling reskilling hiring recruitment recruiter recruiters talent headhunter
    onboard offboard attrition turnover engagement wellbeing well-being hybrid remote
    in-office return-to-office workplace workforce contractor contractors freelancer freelancers
    consultant consultants consultancy outsourcing offshoring nearshoring insourcing vendor
    vendors supplier suppliers sourcing tender tenders tendering bid bids proposal proposals
    contract contracts contractual renewal renewals negotiation negotiations negotiate
    invoice invoicing purchase-order logistics supply-chain inventory warehousing fulfilment
    fulfillment distribution distributor distributors wholesale wholesaler retail retailer
    retailers e-commerce ecommerce marketplace marketplaces dropshipping subscription
    subscriptions freemium premium pricing price-point discounting margin margins revenue
    revenues profit profitability turnover cashflow cash-flow p&l forecasted quarterly
    annual year-over-year yoy quarter-over-quarter qoq month-over-month mom benchmark
    benchmarking kpi kpis metric metrics dashboard dashboards analytics insight insights
    data-driven north-star objective objectives key-results strategy strategic strategist
    tactical operational operations ops bizops revops salesops marketing sales pipeline
    prospect prospects prospecting lead leads qualified mql sql opportunity opportunities
    conversion conversions funnel funnels acquisition activation referral referrals
    retention-rate nps csat customer-success account-management key-account enterprise smb
    mid-market segment segments segmentation persona personas positioning differentiation
    value-proposition usp competitor competitors competitive landscape swot pestle porter's
    benchmark due-diligence merger acquisition divestiture spin-off restructure restructuring
    reorg reorganisation reorganization redundancy redundancies layoff layoffs furlough
    compliance governance policy policies procedure procedures sop sops audit risk risks
    mitigation contingency continuity resilience sustainability esg csr diversity inclusion
    equity belonging dei stakeholder-management change-management transformation digital
    digitisation digitization automation workflow workflows streamline streamlined
    efficiency efficiencies optimisation optimization lean six-sigma kaizen continuous
    improvement best-practice best-practices playbook playbooks framework frameworks
    template templates memo memos briefing debrief debriefing minutes agenda agendas
    action-items follow-up follow-ups touch-base circle-back offsite offsites all-hands
    town-hall webinar webinars keynote presentation presentations deck decks one-pager
    whitepaper whitepapers case-study testimonial testimonials collateral brochure
    newsletter newsletters announcement press-release spokesperson stakeholders'
    """,
    titles="""
    Typen Figma Shopify Discord Asana Jira Atlassian Salesforce Zendesk Airtable Miro Canva
    Telegram Signal Spotify Netflix Reddit Substack Intercom Notion Slack Zoom Confluence Trello
    Monday Basecamp ClickUp Loom Calendly Docusign Dropbox Box Gusto Rippling Deel Workday
    Greenhouse Lever Upwork Fiverr Gumroad Patreon Etsy Amazon Google Microsoft Apple Meta
    Outlook Gmail Teams Excel PowerPoint Word OneDrive SharePoint Yammer Webex Skype
    Pipedrive Freshdesk Freshworks Mailchimp Typeform Tally Qualtrics Gong Outreach Apollo
    Clearbit Crunchbase Glassdoor Indeed
    """,
    mixed="HubSpot LinkedIn YouTube TikTok WhatsApp ClickUp DocuSign SurveyMonkey GoDaddy WeTransfer iMessage FaceTime",
    acronyms="KPI KPIs OKR OKRs SaaS PaaS IaaS B2B B2C D2C SLA SLAs RFP RFPs RFQ CEO CFO COO CTO CMO CPO CRO CHRO VP SVP EVP HR PR ROI P&L NPS CSAT ARR MRR CAC LTV ESG CSR DEI SOP SOPs SMB SME SMEs MVP PoC USP SWOT",
    typos={
        "stakholder": "stakeholder",
        "stakeholer": "stakeholder",
        "deliverbles": "deliverables",
        "delieverable": "deliverable",
        "monetizaton": "monetization",
        "shpoify": "Shopify",
        "linkdin": "LinkedIn",
        "linkedn": "LinkedIn",
        "busines": "business",
        "buisness": "business",
        "bussiness": "business",
        "managment": "management",
        "mangement": "management",
        "stratgy": "strategy",
        "strategey": "strategy",
        "recruitement": "recruitment",
        "procurment": "procurement",
        "logisitcs": "logistics",
        "colleage": "colleague",
        "collegue": "colleague",
        "collegues": "colleagues",
        "schedual": "schedule",
        "shedule": "schedule",
        "calender": "calendar",
        "prioritze": "prioritize",
        "prioritse": "prioritise",
        "accomodate": "accommodate",
        "entreprenuer": "entrepreneur",
        "entrepeneur": "entrepreneur",
        "milstone": "milestone",
        "roadamp": "roadmap",
    },
)

ACADEMIC = PackSpec(
    "academic",
    "Academic & Research",
    "Peer-reviewed publishing, methodology, statistics, and humanities terminology.",
    words="""
    epistemological epistemology historiography methodology methodological methodologies
    empirical empirically peer-reviewed ontological ontology phenomenological phenomenology
    hermeneutics hermeneutic ethnography ethnographic qualitative quantitative longitudinal
    cross-sectional meta-analysis meta-analyses econometrics econometric psychometric
    psychometrics stochastic heteroskedasticity heteroscedasticity multicollinearity
    autocorrelation endogeneity endogenous exogenous counterfactual falsifiability falsifiable
    paradigm paradigms heuristic heuristics pedagogy pedagogical
    abstract abstracts introduction literature review reviews hypothesis hypotheses
    hypothesise hypothesize hypothesised hypothesized theoretical theorise theorize
    conceptual conceptualise conceptualize conceptualisation conceptualization framework
    frameworks operationalise operationalize operationalisation operationalization construct
    constructs validity reliability generalisability generalizability replicability
    reproducibility replication replicate replicated triangulation saturation reflexivity
    positionality interpretivist interpretivism positivist positivism post-positivist
    constructivist constructivism pragmatism pragmatist critical-realism realist
    epistemic ontologically axiology axiological inductive deductive abductive inference
    inferential descriptive correlational causal causality causation correlation
    correlations regression regressions covariate covariates confounder confounders
    confounding moderator mediator mediation moderation interaction variance covariance
    standard-deviation mean median mode distribution distributions normality skewness
    skewed kurtosis outlier outliers parametric non-parametric nonparametric bootstrap
    bootstrapping resampling permutation bayesian frequentist posterior prior likelihood
    estimator estimators unbiased bias biases sampling sample samples stratified cluster
    clustered convenience purposive snowball random randomisation randomization
    randomised randomized quasi-experimental experimental control treatment intervention
    placebo double-blind single-blind cohort case-control cross-over crossover panel
    survey surveys questionnaire questionnaires likert interview interviews semi-structured
    unstructured focus-group thematic coding codebook grounded-theory discourse narrative
    phenomenon phenomena ethnomethodology case-study archival archive archives primary
    secondary tertiary source sources citation citations cite cited citing bibliography
    bibliographies reference references referencing footnote footnotes endnote endnotes
    appendix appendices annotation annotated plagiarism paraphrase paraphrasing quotation
    quotations ibid et al. op. cit. viz. cf. e.g. i.e. thesis theses dissertation
    dissertations monograph monographs manuscript manuscripts preprint preprints postprint
    journal journals proceedings conference symposium symposia colloquium seminar seminars
    workshop keynote panel editor editors editorial reviewer reviewers peer-review
    rebuttal revise resubmit resubmission acceptance rejection impact-factor h-index
    open-access paywall repository repositories doi orcid arxiv pubmed scopus jstor
    tenure tenured professorship postdoc postdoctoral doctoral doctorate candidature
    supervisor supervisors supervisee viva defence defense examiner examiners
    lecturer lecturers lectureship faculty faculties department departments
    undergraduate undergraduates postgraduate postgraduates graduate fellowship fellowships
    grant grants funding funder funders proposal proposals principal-investigator co-investigator
    ethics ethical irb consent informed-consent anonymity anonymised anonymized
    confidentiality data-management dataset datasets codebook replication-package
    interdisciplinary multidisciplinary transdisciplinary humanities sociology sociological
    anthropology anthropological psychology psychological linguistics linguistic
    philosophy philosophical theology theological historiographical archaeology
    archaeological geography geographical demography demographic economics economic
    political-science criminology criminological musicology semiotics semiotic
    structuralism post-structuralism postmodernism postmodern modernism modernist
    postcolonial postcolonialism decolonial decolonisation feminism feminist intersectional
    intersectionality hegemony hegemonic dialectic dialectical teleology teleological
    ontogenetic phylogenetic nomothetic idiographic emic etic praxis habitus discourse-analysis
    """,
    titles="Foucault Derrida Bourdieu Habermas Kant Hegel Heidegger Husserl Wittgenstein Popper Kuhn Weber Durkheim Marx Gramsci Spivak Fanon Butler",
    mixed="PhD PhDs MPhil DPhil MSc MA BSc BA EdD ResearchGate arXiv bioRxiv medRxiv JSTOR PubMed",
    acronyms="ANOVA ANCOVA MANOVA OLS GLM SEM RCT RCTs IRB DOI ORCID ISBN ISSN APA MLA CSL",
    typos={
        "methodolgy": "methodology",
        "methodlogy": "methodology",
        "emperical": "empirical",
        "epistemologcal": "epistemological",
        "hypotheis": "hypothesis",
        "hypothsis": "hypothesis",
        "hypothesises": "hypotheses",
        "analyis": "analysis",
        "anaylsis": "analysis",
        "qualitive": "qualitative",
        "quantitive": "quantitative",
        "reseach": "research",
        "reasearch": "research",
        "bibliograpy": "bibliography",
        "dissertaion": "dissertation",
        "refrence": "reference",
        "refernce": "reference",
        "citiation": "citation",
        "plagarism": "plagiarism",
        "paradime": "paradigm",
        "phenomenom": "phenomenon",
        "theoritical": "theoretical",
        "statisitcal": "statistical",
        "signficant": "significant",
        "signifcant": "significant",
    },
)

ENGINEERING = PackSpec(
    "engineering",
    "Engineering (Mechanical, Electrical, Civil)",
    "Mechanical, electrical, civil and manufacturing engineering vocabulary and standards.",
    words="""
    actuator actuators piezoelectric torque torsion torsional tensile compressive shear
    flexural fatigue creep ductility ductile brittle malleability malleable anisotropic
    isotropic orthotropic viscoelastic viscoelasticity elasticity plasticity hardness
    toughness stiffness modulus moduli strain stress stresses yield deflection deformation
    buckling bending moment moments inertia centroid cantilever cantilevered truss trusses
    girder girders beam beams joist joists rafter rafters lintel lintels column columns
    foundation foundations footing footings pile piles piling retaining abutment abutments
    pier piers formwork rebar reinforcement reinforced prestressed post-tensioned concrete
    aggregate aggregates asphalt bitumen masonry mortar grout grouting geotechnical
    geotextile geomembrane subgrade subsoil topsoil compaction excavation earthworks
    surveying surveyor theodolite levelling leveling benchmark datum gradient gradients
    culvert culverts drainage sewer sewers sewerage stormwater hydraulic hydraulics
    hydrology hydrological pneumatic pneumatics fluid fluids viscosity laminar turbulent
    turbulence reynolds bernoulli venturi nozzle nozzles impeller impellers turbine turbines
    compressor compressors centrifugal axial reciprocating piston pistons crankshaft
    camshaft flywheel gearbox gearboxes gear gears sprocket sprockets bearing bearings
    bushing bushings shaft shafts coupling couplings clutch clutches flange flanges gasket
    gaskets o-ring o-rings seal seals weld welds welding welder brazing soldering riveting
    rivet rivets fastener fasteners bolt bolts torque-wrench tolerance tolerances
    tolerancing datum-reference machining machinist lathe lathes milling cnc grinding
    drilling reaming tapping boring broaching casting castings forging forgings extrusion
    extrusions stamping injection-moulding injection-molding moulding molding thermoforming
    additive subtractive sintering annealing tempering quenching hardening galvanising
    galvanizing anodising anodizing electroplating passivation corrosion oxidation
    thermodynamics thermodynamic enthalpy entropy isentropic adiabatic isothermal isobaric
    convection conduction radiative radiation heat-exchanger exchangers condenser condensers
    evaporator evaporators refrigerant refrigeration hvac boiler boilers chiller chillers
    ductwork insulation thermal conductivity emissivity combustion stoichiometric
    kinematics kinematic dynamics kinetic potential momentum vibration vibrations damping
    damped resonance oscillation oscillations harmonic harmonics frequency frequencies
    amplitude waveform waveforms
    voltage voltages current currents resistance resistances resistor resistors capacitor
    capacitors capacitance inductor inductors inductance impedance reactance conductance
    admittance diode diodes transistor transistors mosfet mosfets igbt thyristor thyristors
    triac rectifier rectifiers inverter inverters converter converters transformer
    transformers relay relays contactor contactors switchgear busbar busbars breaker
    breakers fuse fuses earthing grounding neutral phase three-phase single-phase alternator
    alternators generator generators dynamo motor motors stator rotor rotors armature
    commutator brushless stepper servo servos encoder encoders tachometer potentiometer
    potentiometers rheostat oscilloscope oscilloscopes multimeter multimeters voltmeter
    ammeter ohmmeter wattmeter wattage kilowatt kilowatts megawatt megawatts kilowatt-hour
    microcontroller microcontrollers microprocessor firmware pcb pcbs breadboard schematic
    schematics netlist soldering-iron through-hole surface-mount smd op-amp op-amps
    amplifier amplifiers comparator oscillator oscillators filter filters lowpass highpass
    bandpass attenuation gain decibel decibels signal-to-noise analog analogue digital
    adc dac sampling quantisation pwm modulation demodulation telemetry sensor sensors
    transducer transducers thermocouple thermocouples thermistor strain-gauge
    accelerometer accelerometers gyroscope gyroscopes lidar radar sonar actuation
    control-loop feedback feedforward setpoint overshoot undershoot settling hysteresis
    proportional integral derivative pid plc plcs scada hmi automation robotics robotic
    mechatronics manipulator end-effector kinematic-chain degrees-of-freedom
    cad cam cae fea cfd finite-element simulation simulations prototype prototypes
    prototyping specification specifications datasheet datasheets bill-of-materials bom
    commissioning decommissioning maintenance preventive predictive reliability
    availability maintainability failure-mode fmea root-cause six-sigma lean kaizen
    throughput cycle-time takt bottleneck capacity yield scrap rework
    """,
    titles="SolidWorks AutoCAD Revit Fusion Inventor Abaqus Ansys Comsol Matlab Simulink LabVIEW Arduino Raspberry Siemens Bosch Schneider Honeywell Rockwell Caterpillar",
    mixed="MATLAB CATIA SketchUp KiCad EAGLE LTspice PSpice",
    acronyms="CAD CAM CAE FEA CFD CNC PLC SCADA HMI PCB SMD PWM ADC DAC HVAC FMEA BIM ISO BS EN IEC IEEE ASME ASTM ANSI DIN RAMS",
    typos={
        "torqe": "torque",
        "tolerence": "tolerance",
        "tolerences": "tolerances",
        "voltge": "voltage",
        "capacitator": "capacitor",
        "inductnace": "inductance",
        "impedence": "impedance",
        "resistence": "resistance",
        "hydralic": "hydraulic",
        "pnuematic": "pneumatic",
        "thermodynamcis": "thermodynamics",
        "manufacuring": "manufacturing",
        "maintainence": "maintenance",
        "maintenence": "maintenance",
        "specfication": "specification",
        "schematc": "schematic",
        "oscilliscope": "oscilloscope",
        "micrcontroller": "microcontroller",
    },
)

SCIENCE = PackSpec(
    "science",
    "Science (Biology, Chemistry, Physics)",
    "Life sciences, chemistry, physics, earth and space science terminology.",
    words="""
    photosynthesis chlorophyll chloroplast chloroplasts mitochondria mitochondrion mitochondrial
    ribosome ribosomes ribosomal organelle organelles cytoplasm cytoplasmic cytoskeleton
    nucleus nuclei nucleolus membrane membranes phospholipid phospholipids endoplasmic
    reticulum golgi lysosome lysosomes vacuole vacuoles vesicle vesicles cytosol
    eukaryote eukaryotes eukaryotic prokaryote prokaryotes prokaryotic archaea bacteria
    microorganism microorganisms microbe microbes protist protists fungi fungus spore spores
    chromosome chromosomes chromosomal chromatid chromatids centromere telomere telomeres
    genome genomes genomic genomics proteome proteomics metabolome metabolomics
    transcriptome transcriptomics epigenetics epigenetic methylation acetylation
    transcription translation replication mutation mutations mutagen mutagenic allele
    alleles genotype genotypes phenotype phenotypes phenotypic heterozygous homozygous
    dominant recessive heredity hereditary inheritance mendelian polygenic pleiotropy
    nucleotide nucleotides codon codons anticodon amino peptide peptides polypeptide
    protein proteins enzyme enzymes enzymatic substrate substrates catalyst catalysts
    catalysis catalytic inhibitor inhibitors cofactor cofactors coenzyme metabolism
    metabolic anabolic catabolic glycolysis krebs electron-transport oxidative
    phosphorylation fermentation respiration aerobic anaerobic homeostasis osmosis
    diffusion osmotic isotonic hypotonic hypertonic mitosis meiosis cytokinesis
    gamete gametes zygote embryo embryonic fertilisation fertilization pollination
    germination transpiration xylem phloem stomata stomatal cuticle meristem
    taxonomy taxonomic phylum phyla genus genera species subspecies clade cladistics
    phylogeny phylogenetic evolution evolutionary natural-selection adaptation speciation
    biodiversity ecosystem ecosystems ecology ecological habitat habitats niche biome
    biomes trophic predator predators prey symbiosis symbiotic mutualism parasitism
    commensalism invasive endemic extinction conservation biomass carbon-cycle nitrogen
    atom atoms atomic molecule molecules molecular ion ions ionic covalent valence
    electron electrons proton protons neutron neutrons isotope isotopes isotopic nucleon
    orbital orbitals electronegativity periodic alkali alkaline halogen halogens noble
    transition-metal lanthanide actinide compound compounds element elements mixture
    solution solute solvent solvents solubility soluble insoluble concentration molarity
    molality mole moles molar stoichiometry stoichiometric reactant reactants product
    products reagent reagents yield equilibrium equilibria le-chatelier enthalpy entropy
    exothermic endothermic activation-energy reaction reactions redox oxidation reduction
    oxidising oxidizing reducing acid acids acidic base bases basic alkaline neutralisation
    neutralization titration titrations indicator buffer buffers ph pka hydrolysis
    polymer polymers polymerisation polymerization monomer monomers organic inorganic
    hydrocarbon hydrocarbons alkane alkanes alkene alkenes alkyne alkynes aromatic benzene
    functional-group alcohol alcohols aldehyde aldehydes ketone ketones carboxylic ester
    esters amine amines amide amides isomer isomers isomerism chiral chirality enantiomer
    enantiomers spectroscopy spectroscopic spectrometry spectrometer chromatography
    chromatographic centrifuge centrifugation pipette pipettes burette beaker flask
    precipitate precipitation distillation filtration crystallisation crystallization
    sublimation evaporation condensation electrolysis electrochemistry electrode
    electrodes anode cathode electrolyte
    velocity acceleration displacement momentum impulse kinetic potential gravitational
    gravity newtonian inertia friction torque centripetal centrifugal projectile
    oscillation pendulum wavelength wavelengths frequency amplitude refraction reflection
    diffraction interference polarisation polarization electromagnetic photon photons
    quantum quanta superposition entanglement wavefunction uncertainty relativity
    relativistic spacetime lorentz particle particles boson bosons fermion fermions
    quark quarks lepton leptons hadron hadrons neutrino neutrinos higgs antimatter
    radioactivity radioactive decay half-life fission fusion thermodynamics conservation
    semiconductor semiconductors superconductor superconductivity magnetism magnetic
    electromagnetism inductance capacitance optics optical laser lasers spectrum spectra
    astronomy astronomical astrophysics cosmology cosmological galaxy galaxies nebula
    nebulae supernova supernovae exoplanet exoplanets asteroid asteroids comet comets
    meteor meteorite orbit orbits orbital heliocentric redshift blueshift light-year
    parsec black-hole event-horizon dark-matter dark-energy big-bang
    geology geological tectonic tectonics lithosphere asthenosphere mantle magma lava
    igneous sedimentary metamorphic stratigraphy fossil fossils palaeontology paleontology
    erosion weathering sediment sediments mineral minerals crystal crystalline
    seismology seismic earthquake earthquakes volcano volcanoes volcanic glacier glaciers
    glaciation climatology meteorology atmospheric troposphere stratosphere ozone
    greenhouse anthropogenic albedo permafrost precipitation humidity
    hypothesis hypotheses empirical observation observations experiment experiments
    variable variables control controls replicate replicates calibration calibrate
    uncertainty significant-figures si-units magnitude
    """,
    titles="Darwin Mendel Newton Einstein Curie Faraday Maxwell Planck Bohr Heisenberg Schrodinger Feynman Hawking Kepler Galileo Copernicus Lavoisier Mendeleev Pasteur Franklin Hubble Turing Lovelace",
    mixed="DNA RNA mRNA tRNA rRNA ATP ADP NADH NADPH pH pKa CO2 H2O",
    acronyms="NASA ESA CERN LHC PCR ELISA NMR GC-MS HPLC IUPAC SI UV IR",
    typos={
        "photosythesis": "photosynthesis",
        "photosynthsis": "photosynthesis",
        "mitochondira": "mitochondria",
        "mitocondria": "mitochondria",
        "chromosone": "chromosome",
        "chromosones": "chromosomes",
        "nucleous": "nucleus",
        "molecue": "molecule",
        "electon": "electron",
        "nuetron": "neutron",
        "isotop": "isotope",
        "equilibruim": "equilibrium",
        "catylist": "catalyst",
        "titraton": "titration",
        "chromotography": "chromatography",
        "acceleraton": "acceleration",
        "gravitaional": "gravitational",
        "electromagentic": "electromagnetic",
        "astronmy": "astronomy",
        "experiement": "experiment",
        "expirement": "experiment",
    },
)

DESIGN = PackSpec(
    "design",
    "Design & Creative",
    "Graphic, product, UX/UI and motion design, typography and creative tooling.",
    words="""
    typography typographic typographer typeface typefaces font fonts kerning leading tracking
    ligature ligatures serif serifs sans-serif slab-serif monospace monospaced glyph glyphs
    baseline x-height ascender ascenders descender descenders cap-height weight weights
    italic italics oblique condensed extended variable-font webfont webfonts lettering
    calligraphy hierarchy alignment whitespace negative-space gutter gutters margin margins
    grid grids modular baseline-grid layout layouts composition balance contrast
    proximity repetition rhythm emphasis scale proportion golden-ratio rule-of-thirds
    palette palettes swatch swatches hue hues saturation saturated desaturated luminance
    lightness tint tints shade shades tone tones monochrome monochromatic complementary
    analogous triadic gradient gradients duotone vignette opacity transparency blend
    blending overlay multiply cmyk rgb hex pantone spot-colour spot-color colourway colorway
    wireframe wireframes wireframing mockup mockups mock-up prototype prototypes prototyping
    lo-fi hi-fi high-fidelity low-fidelity storyboard storyboards moodboard moodboards
    sketch sketches sketching ideation brainstorm brainstorming affinity-mapping
    persona personas journey-map user-journey user-flow flows sitemap sitemaps
    information-architecture usability heuristic heuristics affordance affordances
    signifier signifiers microinteraction microinteractions microcopy onboarding
    accessibility accessible a11y legibility readability contrast-ratio screen-reader
    tap-target hit-area focus-state hover hover-state pressed disabled skeleton
    placeholder empty-state toast toasts modal modals dialog dialogs drawer drawers
    tooltip tooltips popover popovers dropdown dropdowns carousel carousels accordion
    accordions breadcrumb breadcrumbs pagination navbar sidebar sidebars hamburger
    tab tabs chip chips badge badges avatar avatars iconography icon icons pictogram
    pictograms illustration illustrations illustrative isometric flat skeuomorphic
    skeuomorphism neumorphism glassmorphism brutalism brutalist minimalism minimalist
    maximalism bauhaus swiss modernist art-deco art-nouveau
    design-system design-systems design-token design-tokens component components variant
    variants auto-layout constraints frame frames artboard artboards canvas layer layers
    mask masking clipping vector vectors raster rasterise rasterize bitmap pixel pixels
    resolution dpi ppi retina vector-based bezier beziers anchor-point path paths stroke
    strokes fill fills outline outlines boolean pathfinder
    branding brand identity logotype logomark wordmark monogram brandmark guidelines
    style-guide brand-book tone-of-voice art-direction creative-director copywriter
    layout-designer packaging dieline bleed crop-marks trim imposition prepress proof
    proofs proofing print-ready offset letterpress screenprint screen-printing risograph
    motion animation animations keyframe keyframes easing ease-in ease-out timing
    tween tweening interpolation parallax transition transitions microanimation lottie
    rendering render renders compositing grading colour-grading color-grading
    photography photographic exposure aperture shutter iso bokeh depth-of-field
    retouch retouching retouched editorial infographic infographics dataviz
    data-visualisation data-visualization chart charts
    ux ui uxui ux-writing user-research usability-testing a/b card-sorting tree-testing
    heatmap heatmaps eye-tracking stakeholder-interview handoff hand-off redline redlines
    spec specs annotation annotations critique critiques iteration iterations
    """,
    titles="Figma Photoshop Lightroom Blender Procreate Framer Webflow Adobe Pantone Helvetica Futura Garamond Bodoni Didot Baskerville Caslon Gotham Avenir Inter Roboto Montserrat Syne Dribbble Behance Spline Rive Lottie Zeplin Maze Balsamiq Affinity Krita Inkscape Gimp Cinema4D Houdini Maya Unsplash Pexels Midjourney",
    mixed="InDesign FigJam ProtoPie AfterEffects DaVinci CorelDRAW",
    acronyms="UX UI UXR CMYK RGB HSL HSB DPI PPI SVG PNG JPEG GIF WEBP AVIF PDF EPS TIFF WCAG AA AAA",
    typos={
        "typograpy": "typography",
        "typogrpahy": "typography",
        "typface": "typeface",
        "kerening": "kerning",
        "wirefame": "wireframe",
        "wirefames": "wireframes",
        "protoype": "prototype",
        "prototpye": "prototype",
        "accessiblity": "accessibility",
        "accesibility": "accessibility",
        "usibility": "usability",
        "useability": "usability",
        "illustartion": "illustration",
        "asthetic": "aesthetic",
        "aesthethic": "aesthetic",
        "palete": "palette",
        "pallette": "palette",
        "pallete": "palette",
        "gradiant": "gradient",
        "photoshp": "Photoshop",
    },
)

MARKETING = PackSpec(
    "marketing",
    "Marketing & Growth",
    "Digital marketing, SEO, paid media, content, CRM and analytics vocabulary.",
    words="""
    marketing marketer marketers growth growth-hacking acquisition activation retention
    referral revenue funnel funnels top-of-funnel mid-funnel bottom-of-funnel conversion
    conversions conversion-rate cro landing-page landing-pages squeeze-page lead-magnet
    leads lead-gen lead-generation nurture nurturing drip drip-campaign campaign campaigns
    audience audiences segmentation segment segments targeting retargeting remarketing
    lookalike lookalikes custom-audience persona personas icp positioning messaging
    value-proposition differentiation tagline taglines slogan slogans copywriting
    copywriter copy headline headlines subject-line subject-lines preheader cta ctas
    call-to-action clickthrough click-through impressions reach frequency engagement
    engagements engagement-rate virality viral shareable organic paid owned earned
    attribution multi-touch first-touch last-touch utm utms tracking pixel pixels cookie
    cookies cookieless first-party third-party zero-party consent-management
    seo sem ppc serp serps keyword keywords long-tail backlink backlinks link-building
    anchor-text domain-authority crawl crawling crawler indexing indexed sitemap
    canonical meta-description title-tag schema-markup rich-snippets featured-snippet
    pagespeed core-web-vitals bounce bounce-rate dwell session sessions pageview
    pageviews traffic referral-traffic direct-traffic organic-traffic
    cpc cpm cpa cpl cpi ctr roas roi ltv cac arpu aov mrr arr churn retention-rate
    cohort cohorts a/b split-test multivariate experiment experimentation hypothesis
    uplift lift incrementality holdout control-group statistical-significance
    content-marketing content-strategy editorial-calendar blog blogging blogger bloggers
    vlog vlogger podcast podcasts podcasting newsletter newsletters email-marketing
    deliverability open-rate unsubscribe unsubscribes opt-in opt-out double-opt-in
    autoresponder automation workflows personalisation personalization dynamic-content
    social-media influencer influencers creator creators ugc ambassador ambassadors
    affiliate affiliates sponsorship sponsorships partnership partnerships co-marketing
    pr press-release earned-media media-kit press-kit brand-awareness awareness
    consideration advocacy loyalty loyalty-programme loyalty-program rewards
    omnichannel multichannel cross-channel touchpoint touchpoints customer-journey
    brand-equity rebrand rebranding brand-voice tone-of-voice storytelling narrative
    hashtag hashtags trending reels stories shorts livestream livestreams livestreaming
    algorithm algorithms reach-rate shares saves comments followers following
    follower-count community community-management moderation sentiment social-listening
    go-to-market gtm launch launches product-launch pricing-page freemium free-trial
    trial trials onboarding upsell upselling cross-sell cross-selling downsell
    win-back reactivation abandoned-cart cart-abandonment checkout
    martech adtech dsp ssp programmatic display banner banners native-ads
    sponsored boosted promoted ad-spend budget bidding bid-strategy quality-score
    """,
    titles="Mailchimp Semrush Ahrefs Moz Hootsuite Klaviyo Hotjar Optimizely Marketo Eventbrite Pardot Sprinklr Brandwatch Canva Buffer Later Sprout Unbounce Leadpages Instapage Kajabi Teachable Squarespace Wix Shopify",
    mixed="HubSpot SurveyMonkey ConvertKit ActiveCampaign GetResponse SendinBlue BuzzSumo WordPress WooCommerce BigCommerce AdWords AdSense AdRoll TikTok YouTube LinkedIn",
    acronyms="SEO SEM PPC SERP CTA CTR CPC CPM CPA CPL ROAS ROI LTV CAC AOV ARPU MRR ARR UGC ICP GTM KPI CRM CMS CDP DMP DSP SSP UTM GA4 B2B B2C D2C",
    typos={
        "campain": "campaign",
        "campaing": "campaign",
        "campagin": "campaign",
        "advertisment": "advertisement",
        "advertisments": "advertisements",
        "marketting": "marketing",
        "markting": "marketing",
        "engagment": "engagement",
        "engagemnt": "engagement",
        "influncer": "influencer",
        "influnecer": "influencer",
        "convertion": "conversion",
        "conversoin": "conversion",
        "retargetting": "retargeting",
        "hastag": "hashtag",
        "hashtgs": "hashtags",
        "audiance": "audience",
        "newsleter": "newsletter",
        "subscibe": "subscribe",
        "algorythm": "algorithm",
        "algoritm": "algorithm",
    },
)

EDUCATION = PackSpec(
    "education",
    "Education & Teaching",
    "Teaching, curriculum, assessment, special educational needs and school administration.",
    words="""
    pedagogy pedagogical pedagogue andragogy curriculum curricula curricular extracurricular
    co-curricular syllabus syllabi scheme-of-work schemes lesson lessons lesson-plan
    lesson-planning learning-objective learning-objectives learning-outcome
    learning-outcomes success-criteria starter plenary plenaries homework coursework
    assignment assignments worksheet worksheets handout handouts textbook textbooks
    workbook workbooks reading-list assessment assessments formative summative diagnostic
    baseline benchmark benchmarking moderation moderated standardisation standardization
    rubric rubrics mark-scheme mark-schemes marking grading grade grades gradebook
    feedback feedforward self-assessment peer-assessment exam exams examination
    examinations invigilation invigilator invigilators mock mocks revision revise
    retake resit resits transcript transcripts report-card reports attainment progress
    progression value-added differentiation differentiated scaffolding scaffold
    scaffolded metacognition metacognitive retrieval-practice spaced-repetition
    interleaving dual-coding cognitive-load working-memory schema schemata mastery
    mastery-learning growth-mindset fixed-mindset resilience oracy literacy numeracy
    phonics phonemic phoneme phonemes grapheme graphemes decoding blending segmenting
    comprehension fluency vocabulary spelling grammar punctuation handwriting
    multiplication times-tables arithmetic fractions decimals percentages algebra
    geometry trigonometry calculus statistics probability
    inclusion inclusive inclusivity send sen senco ehcp ehcps neurodiversity neurodivergent
    neurotypical dyslexia dyslexic dyscalculia dyspraxia dysgraphia autism autistic adhd
    speech-and-language sensory processing accommodations adjustments access-arrangements
    extra-time scribe reader teaching-assistant teaching-assistants learning-support
    safeguarding child-protection designated-safeguarding-lead wellbeing pastoral
    behaviour behavior behaviour-management detention detentions exclusion exclusions
    suspension suspensions attendance punctuality truancy persistent-absence
    timetable timetables timetabling registration form-tutor tutor tutors tutoring
    mentor mentoring headteacher headteachers headmaster headmistress principal
    deputy-head assistant-head head-of-department hod subject-lead governor governors
    trustee trustees academy academies multi-academy-trust maintained free-school
    grammar-school comprehensive independent state-school boarding nursery reception
    preschool pre-school kindergarten primary secondary sixth-form college colleges
    further-education higher-education undergraduate postgraduate apprenticeship
    apprenticeships vocational btec t-level t-levels a-level a-levels gcse gcses
    igcse baccalaureate ib sats key-stage early-years eyfs foundation-stage
    ofsted inspection inspections self-evaluation school-improvement cpd inset
    inset-day inset-days training qualified-teacher-status qts ect ects pgce nqt nqts
    trainee trainees placement placements practicum student-teacher lesson-observation
    observation observations learning-walk drop-in appraisal appraisals performance-management
    edtech e-learning elearning blended-learning flipped-classroom virtual-learning
    vle lms moodle google-classroom online-learning remote-learning asynchronous
    synchronous webinar mooc moocs microlearning gamification badge badges
    parent-teacher parents'-evening open-evening prospectus admissions catchment
    enrolment enrollment matriculation graduation commencement alumni alumnus alumna
    scholarship scholarships bursary bursaries tuition fees student-finance
    """,
    titles="Moodle Kahoot Quizlet Coursera Duolingo Edmodo Seesaw Padlet Nearpod Socrative Udemy Khan Ofsted Ofqual Montessori Steiner",
    mixed="ClassDojo EdX FutureLearn PowerSchool",
    acronyms="SEN SEND SENCO EHCP GCSE GCSEs IGCSE BTEC UCAS SATs EYFS CPD INSET QTS ECT PGCE NQT VLE LMS MOOC IB STEM STEAM ESL EAL EFL TEFL TESOL IELTS TOEFL",
    typos={
        "curriculm": "curriculum",
        "curiculum": "curriculum",
        "curricullum": "curriculum",
        "syllabys": "syllabus",
        "assesment": "assessment",
        "assesments": "assessments",
        "pedagody": "pedagogy",
        "summatve": "summative",
        "formatve": "formative",
        "differntiation": "differentiation",
        "scafolding": "scaffolding",
        "metacogniton": "metacognition",
        "numercy": "numeracy",
        "phoincs": "phonics",
        "safegaurding": "safeguarding",
        "behaivour": "behaviour",
        "behavour": "behaviour",
        "attendence": "attendance",
        "headteacer": "headteacher",
        "aprenticeship": "apprenticeship",
        "scholership": "scholarship",
    },
)

GAMING = PackSpec(
    "gaming",
    "Gaming & Esports",
    "Video games, esports, streaming and game development slang and titles.",
    words="""
    esports e-sports gamer gamers gaming gameplay playthrough playthroughs walkthrough
    walkthroughs speedrun speedruns speedrunning speedrunner speedrunners respawn
    respawned respawning spawn spawned spawning spawnpoint nerf nerfed nerfs buff
    buffed buffs debuff debuffs meta metagame grind grinding grindy farm farming loot
    looting lootbox lootboxes drop drops gacha rng crit crits cooldown cooldowns
    hitbox hitboxes hitscan aimbot wallhack hacker cheater cheaters griefing griefer
    griefers camping camper campers rush rushing kite kiting tank tanking healer healers
    support carry jungle jungler laning lane lanes gank ganking push pushing split-push
    teamfight teamfights clutch ace headshot headshots one-shot oneshot multikill killstreak
    killstreaks deathmatch battle-royale royale moba mmo mmorpg rpg jrpg arpg crpg rts tbs
    fps tps roguelike roguelikes roguelite roguelites metroidvania soulslike soulsborne
    platformer platformers sandbox open-world sidescroller side-scroller shoot-em-up
    beat-em-up hack-and-slash dungeon dungeons crawler raid raids raiding guild guilds
    clan clans party parties matchmaking ranked unranked elo mmr leaderboard leaderboards
    ladder season seasons battle-pass battlepass skin skins cosmetic cosmetics emote emotes
    microtransaction microtransactions dlc dlcs expansion expansions patch patches
    hotfix patch-notes early-access beta alpha playtest playtesting backlog
    achievement achievements trophy trophies completionist completionism
    npc npcs boss bosses miniboss minibosses quest quests questline sidequest sidequests
    cutscene cutscenes lore worldbuilding open-world fast-travel checkpoint checkpoints
    savepoint autosave save-file new-game-plus permadeath hardcore difficulty easy-mode
    controller controllers gamepad gamepads joystick joysticks thumbstick thumbsticks
    trigger triggers haptic haptics keybind keybinds macro macros mouse-sensitivity dpi
    framerate frame-rate fps-drop stutter stuttering input-lag latency ping lag lagging
    netcode rollback tickrate desync servers server-side client-side dedicated-server
    console consoles handheld handhelds pc-gaming crossplay cross-play cross-progression
    streamer streamers streaming livestream livestreams vod vods clip clips highlight
    highlights chat emotes subs subscriber subscribers donation donations raid-train
    moderator mods modding modder modders mod-support shaders texture textures
    rendering raytracing ray-tracing upscaling dlss fsr anti-aliasing vsync resolution
    gamedev game-dev indie indies aaa studio studios publisher publishers devlog
    devlogs level-design game-design sprite sprites tilemap tileset pixel-art voxel
    voxels physics-engine game-engine prefab prefabs
    """,
    titles="Xbox Nintendo Minecraft Fortnite Roblox Valorant Twitch Ubisoft Bethesda Zelda Pokemon Overwatch Warzone Skyrim Witcher Halo Mario Sonic Tetris Diablo Starcraft Warcraft Hearthstone Dota Counter-Strike Rocket Fifa Sims Terraria Stardew Hades Celeste Cuphead Undertale Hollow Elden Sekiro Bloodborne Destiny Splatoon Smash Kirby Metroid Doom Quake Battlefield Fallout Cyberpunk Starfield Baldur's Genshin Riot Activision Blizzard Capcom Sega Konami Bandai Namco Rockstar Epic Valve Steam Kick",
    mixed="PlayStation PS5 PS4 GameCube SteamDeck OBS FaceIt LoL CS2 GTA DualSense",
    acronyms="NPC NPCs DLC DLCs MMO MMORPG RPG JRPG RTS FPS TPS PvP PvE PvPvE AoE DPS XP HUD UI AFK GG GGs AAA DLSS FSR VRR HDR LAN MMR",
    typos={
        "respwan": "respawn",
        "respawing": "respawning",
        "speedurn": "speedrun",
        "achievment": "achievement",
        "achievments": "achievements",
        "acheivement": "achievement",
        "multiplyer": "multiplayer",
        "mulitplayer": "multiplayer",
        "controler": "controller",
        "leaderbaord": "leaderboard",
        "matchmakng": "matchmaking",
        "minecarft": "Minecraft",
        "playstaion": "PlayStation",
        "nintedo": "Nintendo",
        "skyrm": "Skyrim",
        "valorent": "Valorant",
    },
)

UK_PUBLIC_SECTOR = PackSpec(
    "uk-public",
    "NHS & UK Public Sector",
    "NHS, local government, civil service, policing, benefits and UK public bodies.",
    words="""
    safeguarding commissioning commissioner commissioners clinician clinicians multidisciplinary
    triage triaged outpatient outpatients inpatient inpatients paediatric paediatrics
    paediatrician paediatricians orthopaedic orthopaedics gynaecology gynaecological
    obstetric haematology haematologist anaesthetist anaesthetists anaesthetic anaesthesia
    oedema oesophagus oesophageal diarrhoea foetus foetal leukaemia anaemia anaemic
    ischaemic haemorrhage haemoglobin dyspnoea coeliac caesarean
    gp gps surgery surgeries practice-nurse district-nurse health-visitor midwife midwives
    midwifery pharmacist pharmacists pharmacy dispensary prescription prescriptions repeat
    referral referrals waiting-list waiting-lists waiting-times elective electives
    discharge discharges bed-blocking delayed-discharge step-down intermediate-care
    social-care care-home care-homes domiciliary carer carers unpaid-carer respite
    reablement continuing-healthcare personal-budget direct-payments care-plan care-package
    mental-health crisis-team sectioned sectioning detention advocacy capacity
    deprivation-of-liberty best-interests
    a&e ambulance paramedic paramedics urgent-care walk-in minor-injuries 111 999 out-of-hours
    trust trusts foundation-trust integrated-care integrated-care-board primary-care
    secondary-care tertiary-care community-services public-health health-protection
    immunisation immunisations screening vaccination vaccinations booster flu-jab
    council councils councillor councillors local-authority local-authorities borough
    boroughs district districts county counties unitary metropolitan parish parishes
    ward wards constituency constituencies constituent constituents mp mps msp msps
    ms mla mlas peer peers lords commons parliament parliamentary backbench backbencher
    backbenchers frontbench frontbencher shadow cabinet minister ministers ministerial
    secretary-of-state permanent-secretary civil-servant civil-servants civil-service
    whitehall department departments directorate directorates agency agencies arm's-length
    quango quangos non-departmental statutory statutory-instrument legislation bill bills
    act acts royal-assent white-paper green-paper consultation consultations select-committee
    inquiry inquiries enquiry enquiries freedom-of-information foi subject-access
    devolution devolved devolve combined-authority mayoral mayor mayors levelling-up
    council-tax business-rates precept grant grants funding-formula spending-review
    budget budgets autumn-statement procurement framework frameworks tender tendering
    contract contracts outsourcing commissioning-cycle value-for-money benefits benefit
    universal-credit jobseeker's housing-benefit pension-credit state-pension
    disability attendance-allowance carer's-allowance personal-independence-payment
    work-capability-assessment sanction sanctions jobcentre jobcentres work-coach
    housing social-housing council-housing housing-association housing-associations
    homelessness rough-sleeping temporary-accommodation tenancy tenancies landlord
    landlords right-to-buy planning planning-permission planning-application
    building-control listed-building conservation-area green-belt brownfield greenfield
    highways pothole potholes bin bins refuse recycling fly-tipping street-lighting
    library libraries leisure-centre leisure-centres youth-services
    police policing constabulary constabularies officer officers pcso pcsos detective
    sergeant inspector superintendent chief-constable custody arrest arrests caution
    cautions charge charged bail remand magistrates crown-court probation parole
    prison prisons offender offenders reoffending rehabilitation community-order
    youth-offending antisocial anti-social neighbourhood neighbourhoods
    fire-and-rescue firefighter firefighters coastguard lifeboat
    ofsted inspection inspections inspectorate regulator regulators ombudsman
    accountability transparency audit audits auditor national-audit-office
    """,
    titles="Whitehall Westminster Holyrood Senedd Stormont Downing Hansard Ofsted Ofcom Ofgem Ofwat Ofqual Healthwatch Jobcentre Gov Nhs",
    mixed="DfE DfT DHSC DLUHC MHCLG DWP HMRC HMT HMCTS HMPPS DVLA DVSA DBS CQC NICE MHRA UKHSA ICB ICBs ICS PCN PCNs CCG CCGs GPs MPs MSPs MLAs PCSOs NHSE",
    acronyms="NHS GP A&E ICU ITU HDU CAMHS IAPT EHCP SEND PIP ESA JSA UC DLA DoLS LPA FOI DPA ONS OBR BBC PCSO CPS IOPC",
    typos={
        "safegaurding": "safeguarding",
        "comissioning": "commissioning",
        "commisioning": "commissioning",
        "councilor": "councillor",
        "counciller": "councillor",
        "goverment": "government",
        "govenment": "government",
        "parliment": "parliament",
        "parlaiment": "parliament",
        "ministery": "ministry",
        "secetary": "secretary",
        "secratary": "secretary",
        "constituancy": "constituency",
        "legistlation": "legislation",
        "legislaton": "legislation",
        "beurocracy": "bureaucracy",
        "burocracy": "bureaucracy",
        "neighbourood": "neighbourhood",
        "paediatic": "paediatric",
        "anaethetist": "anaesthetist",
        "perscription": "prescription",
        "ambulence": "ambulance",
        "hospitol": "hospital",
        "receieve": "receive",
    },
)

AFRICAN_NAMES = PackSpec(
    "african-names",
    "Nigerian & African Names and Places",
    "Nigerian (Igbo, Yoruba, Hausa) and pan-African names, cities, countries, food and culture.",
    words="""
    jollof suya egusi amala ewedu gbegiri akara moi-moi moin-moin puff-puff chin-chin fufu
    garri gari eba ogbono okra efo-riro pepper-soup nkwobi isi-ewu abacha ofada asun
    kilishi zobo kunu fura tuwo masa dambu boli plantain dodo ugba ukwa oha afang edikang-ikong
    banga ofe-onugbu bitterleaf waakye kenkey banku kelewele shito fufu ugali sukuma
    nyama-choma chapati mandazi pilau injera teff berbere jollof-rice bunny-chow bobotie
    biltong boerewors chakalaka pap sadza mealie mealies
    agbada buba iro gele aso-oke aso-ebi ankara kente dashiki kaftan isiagu george-wrapper
    babban-riga
    naira kobo cedi cedis shilling shillings rand birr dalasi leone
    danfo okada keke molue harmattan owambe nollywood afrobeats afrobeat highlife juju
    fuji apala amapiano kwaito gqom bongo benga makossa soukous mbalax
    ubuntu harambee uhuru jambo karibu habari asante sawubona akwaaba ndewo ekaabo sannu
    pidgin yoruba igbo hausa fulani ijaw kanuri tiv ibibio efik edo urhobo itsekiri
    swahili kiswahili amharic zulu xhosa sesotho setswana shona ndebele kinyarwanda
    luganda wolof twi akan ewe ga fante somali oromo tigrinya berber
    """,
    titles="""
    Chukwuemeka Chinedu Chidi Chioma Ifeanyi Ikenna Nnamdi Nneka Obinna Ogechi Uchenna
    Ugochukwu Adaeze Amaka Chiamaka Ebere Emeka Ezinne Ngozi Nkechi Nkem Onyeka Somtochukwu
    Kelechi Kosisochukwu Oluchi Ifunanya Ijeoma Uzoma Okechukwu Chibuike Chinonso Chinwe
    Tochukwu Nwabueze Nwosu Okafor Okonkwo Okeke Nwankwo Onwuka Anyanwu Ugwu Ogbonna Chukwu
    Chimamanda Chinua Ngozika Chidinma Chiamaka Adaobi Nkiruka Obiageli Chisom Chinaza Ebuka
    Ikechukwu Chukwudi Chidubem Ekene Kenechukwu Nonso Ugonna Zikora Amarachi Chidera
    Adebayo Adewale Adeola Adeyemi Akinwale Babatunde Bolanle Bukola Folake Funmilayo Ibukun
    Kehinde Taiwo Olumide Olusegun Oluwaseun Oluwatobi Oluwafemi Temitope Titilayo Yetunde
    Ayomide Damilola Damilare Ifeoluwa Mayowa Morenikeji Omolara Omotola Segun Tunde Bisi
    Dayo Femi Kemi Lekan Niyi Seyi Toyin Wole Abiodun Adebisi Ajayi Akinola Balogun Fashola
    Ogunbanjo Ogunleye Oladipo Olawale Adeleke Adekunle Adesina Adeniyi Akintola Olamide
    Oyinkansola Tolulope Opeyemi Oluwadamilare Feyisayo Ayodeji Ayobami Adetola Oreoluwa
    Abubakar Aisha Aminu Bashir Danjuma Garba Hadiza Hafsat Ibrahim Idris Jibril Kabiru
    Lawal Maryam Mustapha Nasir Rabiu Sadiq Salisu Shehu Suleiman Usman Yakubu Zainab
    Zubairu Aliyu Auwal Balarabe Dahiru Gambo Haruna Isah Lamido Muhammadu Tijjani Yahaya
    Kwame Kofi Akosua Yaw Abena Kwabena Efua Esi Kojo Kwesi Mensah Owusu Asante Boateng
    Osei Addo Amoah Adjei Ama Akua Afua Adwoa Kwaku Kwadwo Yaa Agyeman Ofori Appiah
    Wanjiru Njeri Kamau Kimani Mwangi Otieno Odhiambo Achieng Akinyi Wafula Barasa Chebet
    Kiprop Kipchoge Mutua Mwende Nyambura Wambui Wairimu Ngugi Onyango Ochieng Wanjiku
    Thabo Sipho Themba Lindiwe Nomsa Zanele Thandiwe Nokuthula Mandla Bongani Sibusiso
    Siyabonga Lerato Palesa Tshepo Kagiso Naledi Lwazi Ayanda Nkosana Zodwa Tendai Tatenda
    Farai Chipo Tafadzwa Kudzai Nyasha Chiedza Mbali Zinhle Sizwe Vusi Nomvula Busisiwe
    Abebe Alemayehu Tigist Selam Mulugeta Meseret Yohannes Desta Dawit Girma Tesfaye
    Aminata Mamadou Ousmane Ibrahima Fatoumata Moussa Cheikh Seydou Abdoulaye Mariama
    Achebe Soyinka Adichie Mandela Nkrumah Nyerere Kenyatta Okri Mbeki Biko Lumumba Sankara
    Selassie Maathai Makeba Kuti Fela Awolowo Azikiwe Obasanjo Tinubu Okonjo-Iweala
    Lagos Abuja Kano Ibadan Enugu Onitsha Owerri Calabar Kaduna Ilorin Abeokuta Akure Asaba
    Warri Uyo Yola Maiduguri Sokoto Minna Lokoja Makurdi Gombe Bauchi Katsina Awka Nsukka
    Ikeja Lekki Ikoyi Yaba Surulere Ajah Ikorodu Badagry Epe Oshodi Agege Ogbomosho Osogbo
    Ife Ijebu Ondo Ekiti Ogun Oyo Osun Kwara Kogi Benue Nasarawa Plateau Taraba Adamawa Borno
    Yobe Jigawa Kebbi Zamfara Niger Delta Bayelsa Rivers Anambra Imo Abia Ebonyi Akwa Ibom
    Port-Harcourt Kumasi Takoradi Tema Tamale Accra Mombasa Kisumu Nakuru Eldoret Nairobi
    Kampala Entebbe Jinja Gulu Dodoma Arusha Zanzibar Mwanza Kigali Bujumbura Dakar Abidjan
    Bamako Ouagadougou Niamey Conakry Freetown Monrovia Banjul Bissau Lome Cotonou Porto-Novo
    Lusaka Harare Bulawayo Gaborone Windhoek Maputo Luanda Kinshasa Brazzaville Douala
    Yaounde Libreville Malabo Bangui Ndjamena Khartoum Juba Addis Ababa Asmara Djibouti
    Mogadishu Hargeisa Antananarivo Lilongwe Blantyre Maseru Mbabane Johannesburg Pretoria
    Durban Soweto Cairo Alexandria Tunis Algiers Rabat Casablanca Marrakech Tripoli Benghazi
    Nigeria Ghana Kenya Uganda Tanzania Rwanda Burundi Ethiopia Eritrea Somalia Somaliland
    Sudan Egypt Libya Tunisia Algeria Morocco Mauritania Senegal Gambia Mali Burkina Faso
    Liberia Cameroon Gabon Congo Angola Zambia Zimbabwe Malawi Mozambique Botswana Namibia
    Lesotho Eswatini Madagascar Mauritius Seychelles Comoros Togo Benin Sahara Sahel
    Kilimanjaro Serengeti Maasai Masai Okavango Zambezi Limpopo Ashanti Zulu Xhosa Yoruba
    Igbo Hausa Fulani Swahili Amharic Wolof Akan Ewe Nollywood Afrobeats Jollof
    """,
    mixed="Okonjo-Iweala Port-Harcourt GTBank FirstBank UBA Paystack Flutterwave Interswitch Moniepoint OPay PalmPay Jumia Konga MoMo M-Pesa",
    acronyms="NAFDAC INEC NNPC CBN FIRS EFCC ICPC JAMB WAEC NECO NYSC UNILAG ASUU NIN BVN NEPA PHCN MTN DSTV ECOWAS AU KNUST UCT AFCON",
    titles_are_names=True,
    typos={
        "nigera": "Nigeria",
        "nigerai": "Nigeria",
        "lagso": "Lagos",
        "abjua": "Abuja",
        "jollf": "jollof",
        "jolof": "jollof",
        "chukwuemka": "Chukwuemeka",
        "oluwasuen": "Oluwaseun",
        "olusgun": "Olusegun",
        "babtunde": "Babatunde",
        "adebyo": "Adebayo",
        "ngozzi": "Ngozi",
        "nairbi": "Nairobi",
        "johanesburg": "Johannesburg",
        "johannesberg": "Johannesburg",
        "kilimanjro": "Kilimanjaro",
        "ethopia": "Ethiopia",
        "ethiopa": "Ethiopia",
        "zimbabwae": "Zimbabwe",
        "mozambiqe": "Mozambique",
        "tanzana": "Tanzania",
        "camerron": "Cameroon",
    },
)

PACKS: tuple[PackSpec, ...] = (
    PROGRAMMING,
    MEDICINE,
    FINANCE,
    LAW,
    BUSINESS,
    ACADEMIC,
    ENGINEERING,
    SCIENCE,
    DESIGN,
    MARKETING,
    EDUCATION,
    GAMING,
    UK_PUBLIC_SECTOR,
    AFRICAN_NAMES,
)

# Dictionary also lists these as common nouns, but in practice they are names.
ALWAYS_CAPITALISED: frozenset[str] = frozenset({"morocco"})

# Brands registered in the core lexicon too, so their casing works with every pack off.
CORE_BRAND_PACKS: tuple[str, ...] = ("programming", "business")


def pack_metadata() -> list[dict[str, str]]:
    return [{"id": p.pack_id, "name": p.name, "description": p.description} for p in PACKS]


def _casing_entries(
    spec: PackSpec, is_common_word: Callable[[str], bool]
) -> dict[str, tuple[CasingFlag, str | None]]:
    """lowercase -> (casing flag, exact display or None)."""
    out: dict[str, tuple[CasingFlag, str | None]] = {}
    for title in _w(spec.titles):
        low = title.lower()
        if is_common_word(low) and low not in ALWAYS_CAPITALISED:
            # An everyday word as well ("signal", "slack", "grace"): only capitalise in context.
            out[low] = (CasingFlag.PROPER_AMBIGUOUS, None)
        elif spec.titles_are_names or low in ALWAYS_CAPITALISED:
            out[low] = (CasingFlag.TITLE_ONLY | CasingFlag.PROPER_NOUN, None)
        else:
            out[low] = (CasingFlag.TITLE_ONLY, title)
    for mixed in _w(spec.mixed):
        low = mixed.lower()
        if is_common_word(low) and mixed[0].isupper() and mixed[1:].islower():
            out[low] = (CasingFlag.PROPER_AMBIGUOUS, None)
        elif is_common_word(low) and mixed.isupper():
            # "NICE", "EAGLE": an acronym that is also an everyday word. Shouted only in context.
            out[low] = (CasingFlag.PROPER_AMBIGUOUS | CasingFlag.UPPER_ONLY, mixed)
        else:
            out[low] = (CasingFlag.EXACT_MIXED, mixed)
    for acro in _w(spec.acronyms):
        low = acro.lower()
        if is_common_word(low):
            continue  # "it", "us", "aid" ... must never be shouted
        if acro.isupper() or not any(c.islower() for c in acro):
            out[low] = (CasingFlag.UPPER_ONLY, acro)
        else:
            out[low] = (CasingFlag.EXACT_MIXED, acro)
    return out


FORCED_CASING = (
    CasingFlag.UPPER_ONLY | CasingFlag.EXACT_MIXED | CasingFlag.TITLE_ONLY | CasingFlag.PROPER_NOUN
)


def forced_caps_violations(
    words: dict[str, dict[str, object]], is_common_word: Callable[[str], bool]
) -> list[str]:
    """
    Pack words that force capitals on a word which is also an everyday word and carry no
    context gate ('nice' -> 'NICE', 'bill' -> 'Bill' everywhere). Empty when the pack is safe.
    """
    bad: list[str] = []
    for low, info in words.items():
        flag = CasingFlag(int(info.get("casing_flag", 0)))  # type: ignore[call-overload]
        if flag & FORCED_CASING and not flag & CasingFlag.PROPER_AMBIGUOUS and is_common_word(low):
            if low in ALWAYS_CAPITALISED:
                continue
            bad.append(low)
    return sorted(bad)


def gate_forced_caps(
    words: dict[str, dict[str, object]], is_common_word: Callable[[str], bool]
) -> list[str]:
    """Turn every ungated forced-capital entry on a common word into an ambiguous one."""
    fixed: list[str] = []
    for low in forced_caps_violations(words, is_common_word):
        info = words[low]
        flag = CasingFlag(int(info["casing_flag"]))  # type: ignore[call-overload]
        exact = info.get("exact_casing")
        shout = bool(flag & CasingFlag.UPPER_ONLY) or (isinstance(exact, str) and exact.isupper())
        new_flag = CasingFlag.PROPER_AMBIGUOUS | (CasingFlag.UPPER_ONLY if shout else CasingFlag.LOWER)
        info["casing_flag"] = int(new_flag)
        info["exact_casing"] = (str(exact) if shout and exact else low.upper()) if shout else None
        fixed.append(low)
    return fixed


def build_pack_payload(
    spec: PackSpec,
    released_at: str,
    is_common_word: Callable[[str], bool] = lambda _w: False,
) -> dict[str, object]:
    words: dict[str, dict[str, object]] = {}
    for word in _w(spec.words):
        low = word.lower()
        if low.endswith(".") or "/" in low:
            continue
        words[low] = {"log_freq": WORD_FREQ, "casing_flag": 0, "exact_casing": None}
    for low, (flag, exact) in _casing_entries(spec, is_common_word).items():
        words[low] = {"log_freq": WORD_FREQ + 0.2, "casing_flag": int(flag), "exact_casing": exact}
    gate_forced_caps(words, is_common_word)  # build-time audit: no ungated caps on a common word
    typos = {k.lower(): v for k, v in spec.typos.items() if k.lower() != v.lower()}
    return {
        "pack_id": spec.pack_id,
        "name": spec.name,
        "version": PACK_VERSION,
        "released_at": released_at,
        "words": words,
        "direct_typos": typos,
    }


def build_domain_packs(
    released_at: str, is_common_word: Callable[[str], bool] = lambda _w: False
) -> dict[str, dict[str, object]]:
    return {p.pack_id: build_pack_payload(p, released_at, is_common_word) for p in PACKS}


def core_registered_brands(
    is_common_word: Callable[[str], bool] = lambda _w: False,
) -> dict[str, tuple[CasingFlag, str]]:
    """Unambiguous brand casings from the core packs, for the always-on lexicon."""
    out: dict[str, tuple[CasingFlag, str]] = {}
    for spec in PACKS:
        if spec.pack_id not in CORE_BRAND_PACKS:
            continue
        for low, (flag, exact) in _casing_entries(spec, is_common_word).items():
            if exact and exact != low and flag & (CasingFlag.TITLE_ONLY | CasingFlag.EXACT_MIXED):
                out[low] = (flag, exact)
    return out
