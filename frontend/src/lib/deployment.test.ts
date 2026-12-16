import { afterEach, describe, expect, it } from "vitest";
import { currentDeployment, envFile, envFileWhere, hostLabel, rememberDeployment, resetDeployment, restartCommand, serverName, ServerName } from "./deployment";

afterEach(() => resetDeployment());

describe("deployment copy", () => {
  it("names Docker's .env, compose and 'your server'", () => {
    expect(envFile("docker")).toBe(".env");
    expect(envFileWhere("docker")).toBe("next to docker-compose.yml");
    expect(restartCommand("docker")).toBe("docker compose up -d");
    expect(serverName("docker")).toBe("your server");
    expect(hostLabel("docker")).toBe("Server");
  });
  it("names backend/.env, deploy/scrollback and the Mac natively", () => {
    expect(envFile("native")).toBe("backend/.env");
    expect(restartCommand("native")).toBe("deploy/scrollback restart");
    expect(ServerName("native")).toBe("Your Mac");
    expect(hostLabel("native")).toBe("Mac");
  });
  it("says 'your server' until the server has said how it runs", () => {
    expect(currentDeployment()).toBeNull();
    expect(serverName()).toBe("your server");
  });
  it("remembers what /api/settings reported and ignores junk", () => {
    rememberDeployment("native");
    expect(currentDeployment()).toBe("native");
    expect(serverName()).toBe("your Mac");
    rememberDeployment(undefined);
    rememberDeployment("kubernetes" as never);
    expect(currentDeployment()).toBe("native");
  });
});
