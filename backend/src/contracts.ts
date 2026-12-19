import { OpenAPIObject } from "@nestjs/swagger";

// Describe the public projections only. Prisma's User type includes passwordHash.
const fields = {
  Organization: "id name createdAt",
  User: "id email role orgId createdAt",
  Camera: "id name orgId source kind createdAt updatedAt",
  Worker: "id name orgId capacity createdAt",
  Session: "id orgId workerId cameraId createdAt endedAt",
  BehaviorEvent:
    "id orgId sessionId trackId anonymousSlot label confidence createdAt",
  Alert: "id orgId eventId message createdAt",
  Token: "accessToken tokenType expiresIn",
  Error: "statusCode message",
};
const models: Record<string, string> = {
  auth: "Token",
  organization: "Organization",
  users: "User",
  cameras: "Camera",
  workers: "Worker",
  sessions: "Session",
  events: "BehaviorEvent",
  alerts: "Alert",
};

function field(name: string) {
  if (["capacity", "trackId", "expiresIn", "statusCode"].includes(name))
    return { type: "integer" };
  if (name === "confidence") return { type: "number" };
  if (name === "id" || name.endsWith("Id"))
    return { type: "string", format: "uuid" };
  if (name.endsWith("At"))
    return {
      type: "string",
      format: "date-time",
      nullable: name === "endedAt",
    };
  return { type: "string" };
}

export function contracts(doc: OpenAPIObject) {
  const schemas = doc.components!.schemas!;
  for (const [name, columns] of Object.entries(fields)) {
    const required = columns.split(" ");
    schemas[name] = {
      type: "object",
      required,
      properties: Object.fromEntries(required.map((key) => [key, field(key)])),
    };
  }
  for (const [path, item] of Object.entries(doc.paths)) {
    const resource = path.split("/")[2];
    const model = models[resource];
    if (!model) continue;
    for (const method of ["get", "post", "patch", "put", "delete"] as const) {
      const op = item[method];
      if (!op) continue;
      const array =
        method === "get" && resource !== "organization" && !path.includes("{");
      const ref = { $ref: "#/components/schemas/" + model };
      const success =
        method === "post" && !path.endsWith("/login") ? "201" : "200";
      op.responses[success] = {
        description: model,
        content: {
          "application/json": {
            schema: array ? { type: "array", items: ref } : ref,
          },
        },
      };
      op.responses.default = {
        description:
          "Validation, authentication, authorization, missing record, conflict or server error",
        content: {
          "application/json": {
            schema: { $ref: "#/components/schemas/Error" },
          },
        },
      };
    }
  }
}
