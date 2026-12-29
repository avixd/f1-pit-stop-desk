import type { ConnectorsRuntime, TypedConnectorsApi } from "@microsoft/rayfin-connectors";
import { fabricSemanticModel, type FabricSemanticModel } from "@microsoft/rayfin-connector-fabric-semanticmodel";
import { connectorConfig, type RaceModelSchema } from "../../rayfin/connectors/raceModel/schema";

export type SemanticModelConnectors = TypedConnectorsApi<Record<string, FabricSemanticModel<"executeQuery">>>;
export type AppConnectorsSchema = { raceModel: RaceModelSchema };
export const connectorConfigs = { raceModel: connectorConfig };
export const connectorRuntimes: ConnectorsRuntime = { raceModel: fabricSemanticModel() };
