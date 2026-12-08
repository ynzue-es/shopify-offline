import js from "@eslint/js";
import globals from "globals";

export default [
  js.configs.recommended,
  {
    files: ["static/**/*.js"],
    languageOptions: { ecmaVersion: 2023, sourceType: "script", globals: globals.browser },
    rules: { "no-unused-vars": "error", eqeqeq: "error", "prefer-const": "error", "no-var": "error" },
  },
];
