// The part of `pgq view --format json` this mod draws.
export type ProjectSummary = {
  name: string
  repository: string | null
  services: number
  features: number
  files: number
  mapped: number
}

export type Focus =
  | { path: string; project: 'product-graph'; self: true; purpose: string }
  | { path: string; project: string | null; mapped: false; owners?: string[] }
  | {
      path: string
      project: string
      mapped: true
      services: string[]
      capabilities: string[]
      features: string[]
      owners: string[]
      radius: string[]
      definitions: string[]
      evidence: { fact: string; line: number | null }[]
    }

export type FeatureRow = {
  key: string
  label: string
  capabilities: string[]
  services: string[]
  radius: string[]
}

export type ServiceRow = {
  key: string
  label: string
  kind: string
  path: string | null
  files: number
  capabilities: string[]
  callers: string[]
  radius: string[]
  incidents: number
  changes: number
}

export type View = {
  version: 1
  project: string | null
  projects: ProjectSummary[]
  focus: Focus | null
  fresh: boolean | null
  commit: string | null
  total_services: number
  features: FeatureRow[]
  services: ServiceRow[]
}

export type Loaded =
  | { status: 'ok'; view: View }
  | { status: 'error'; message: string }
  | null

declare module 'claude-code' {
  interface PluginState {
    // `focus` is the last file Claude read or edited; `project` and `feature`
    // are what the person picked in the pane, null for the default.
    'product-graph': {
      loaded: Shaped<Loaded>
      focus: string | null
      project: string | null
      feature: string | null
    }
  }
}
