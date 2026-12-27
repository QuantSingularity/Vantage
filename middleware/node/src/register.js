"use strict";

const { VantageConfig } = require("./config");
const { startTracing } = require("./tracing");

startTracing(new VantageConfig());
