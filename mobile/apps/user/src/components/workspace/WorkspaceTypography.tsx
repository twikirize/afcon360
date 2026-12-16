import React, { createContext, useContext } from "react";
import type { ReactNode } from "react";
import { useFonts } from "expo-font";

const WorkspaceTypographyContext = createContext(false);

export function WorkspaceTypographyProvider({ children }: { children: ReactNode }) {
  const [fontsLoaded] = useFonts({
    Fraunces: require("../../../assets/fonts/Fraunces-Variable.ttf"),
    DMSans: require("../../../assets/fonts/DM-Sans-Variable.ttf"),
  });

  return (
    <WorkspaceTypographyContext.Provider value={fontsLoaded}>
      {children}
    </WorkspaceTypographyContext.Provider>
  );
}

export function useWorkspaceTypography() {
  return useContext(WorkspaceTypographyContext);
}
