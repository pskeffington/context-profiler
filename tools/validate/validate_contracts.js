"use strict";
const fs = require("fs");
const path = require("path");
const Ajv = require("ajv");

const root = path.resolve(__dirname, "..", "..");
const ajv = new Ajv({ allErrors: true });
const schemaDir = path.join(root, "contracts");
const compiled = {};

for (const file of fs.readdirSync(schemaDir).filter((name) => name.endsWith(".schema.json")).sort()) {
  const schema = JSON.parse(fs.readFileSync(path.join(schemaDir, file), "utf8"));
  compiled[schema.$id] = ajv.compile(schema);
}

const manifest = JSON.parse(fs.readFileSync(path.join(root, "fixtures", "manifest.json"), "utf8"));
const failures = [];
const report = { compiled: Object.keys(compiled).sort(), checks: {} };

function run(group, schemaId, filePath, expectValid) {
  const instance = JSON.parse(fs.readFileSync(filePath, "utf8"));
  const validate = compiled[schemaId];
  const ok = validate(instance);
  const label = path.relative(root, filePath);
  if (ok !== expectValid) {
    failures.push({ group, file: label, valid: ok, errors: validate.errors });
  }
  return ok;
}

const requestId = "context_profiler.request.v1";
const validRequests = manifest.valid.map((name) => path.join(root, "fixtures", "requests", `${name}.json`));
report.checks.valid_requests_pass = validRequests.filter((file) => run("valid_request", requestId, file, true)).length;

const invalidNames = Object.keys(manifest.invalid).sort();
const schemaLevel = [];
for (const name of invalidNames) {
  const instance = JSON.parse(fs.readFileSync(path.join(root, "fixtures", "requests", `${name}.json`), "utf8"));
  if (!compiled[requestId](instance)) {
    schemaLevel.push(name);
  }
}
const expectedSchemaLevel = ["invalid_schema"];
report.checks.invalid_requests_failing_schema = schemaLevel;
if (JSON.stringify(schemaLevel) !== JSON.stringify(expectedSchemaLevel)) {
  failures.push({ group: "layering", detail: "only invalid_schema should fail the request schema", observed: schemaLevel });
}

const taskDir = path.join(root, "fixtures", "tasks");
const tasks = fs.readdirSync(taskDir).filter((name) => name.endsWith(".json")).sort();
report.checks.tasks_pass = tasks.filter((name) => run("task", "context_profiler.task.v1", path.join(taskDir, name), true)).length;

const expectedDir = path.join(root, "fixtures", "expected");
const expectations = fs.readdirSync(expectedDir).filter((name) => name.endsWith(".json")).sort();
report.checks.expectations_pass = expectations.filter((name) => run("expectation", "context_profiler.qualification.v1", path.join(expectedDir, name), true)).length;

report.checks.expected_totals = { requests: validRequests.length, tasks: tasks.length, expectations: expectations.length };
report.failures = failures;
console.log(JSON.stringify(report, null, 2));
process.exit(failures.length === 0 ? 0 : 1);
