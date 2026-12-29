import type { ConnectorConfig } from "@microsoft/rayfin-connectors";
import type { FabricSemanticModel } from "@microsoft/rayfin-connector-fabric-semanticmodel";

export type RaceModelSchema = FabricSemanticModel<"executeQuery">;

export const connectorConfig = {
    connector: "fabric-semanticmodel",
} as const satisfies ConnectorConfig;
