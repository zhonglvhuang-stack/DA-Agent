import { localClient } from '../mocks/client'
import type { GovernanceClient } from './governance'

// Only the demo workbench uses the bundled sample protocol.
export const client: GovernanceClient = localClient
