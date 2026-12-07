-- An endpoint's own request headers (server ModelEndpointModel.extra_headers): bifrost's passthrough header, say.
ALTER TABLE "ModelEndpoint" ADD COLUMN "extraHeaders" TEXT NOT NULL DEFAULT '{}';
