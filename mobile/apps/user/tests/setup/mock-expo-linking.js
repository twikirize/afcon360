// Expo Router's testing utilities resolve expo-linking's JavaScript module.
 // Its native ExpoLinking binding is unavailable in Node/Jest, so expose the minimal
 // native surface used by URL parsing and event subscription before test modules load.
globalThis.expo = globalThis.expo ?? {};
globalThis.expo.modules = globalThis.expo.modules ?? {};
globalThis.expo.modules.ExpoLinking = {
  getLinkingURL: () => null,
  clearInitialURL: () => {},
  addListener: () => ({ remove: () => {} }),
  removeListeners: () => {}
};
