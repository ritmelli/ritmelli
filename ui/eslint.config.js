import js from "@eslint/js";
import globals from "globals";

export default [
  js.configs.recommended,
  {
    languageOptions: { globals: globals.browser },
    rules: { eqeqeq: "error", "no-shadow": "error" },
  },
  {
    files: ["src/layouts/*.js"],
    rules: {
      "no-restricted-syntax": ["error", {
        selector: "CallExpression[callee.property.name=/^(querySelector(All)?|closest)$/][arguments.0.value=/[.#[]/]",
        message: "Take the part from what the mount of its piece returns, or ask a function the piece exports.",
      }],
    },
  },
];
