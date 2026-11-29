/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_PUBLIC_DEMO?: string;
  readonly VITE_PRIVATE_WORKSPACE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
