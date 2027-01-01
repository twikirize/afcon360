module.exports = {
  preset: "jest-expo",
  setupFiles: ["<rootDir>/tests/setup/mock-expo-linking.js"],
  testMatch: ["<rootDir>/tests/**/*.test.[jt]s?(x)"],
  clearMocks: true,
  restoreMocks: true,
  collectCoverageFrom: [
    "src/**/*.{ts,tsx}",
    "!src/**/*.d.ts",
    "!src/**/types/**"
  ],
  coverageDirectory: "<rootDir>/coverage",
  coverageReporters: ["text", "lcov"]
};
