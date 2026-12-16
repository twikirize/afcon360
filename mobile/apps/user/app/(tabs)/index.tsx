import React, { useCallback, useEffect, useRef, useState } from 'react';
import { InteractionManager, NativeScrollEvent, NativeSyntheticEvent, RefreshControl, ScrollView, StyleSheet, Text, View, StatusBar } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';
import { userOfflineRepository } from '../../src/offline/repositories';
import { useAuth } from '../../src/auth/AuthProvider';
import { spacing, radii } from '../../src/theme/tokens';
import { homeDesign } from '../../src/theme/tokens';
import {
  HomeHeader,
  HomeHeroBanner,
  HomeSectionHeader,
  HomeServiceGrid,
  WalletCard,
  AdventureFeed,
} from '../../src/components/home';

export default function UserHome() {
  const router = useRouter();
  const { user, isOffline, lastVerifiedAt, offlineStorageError, retryRestoreSession } = useAuth();
  const [refreshing, setRefreshing] = useState(false);
  const [serviceImagesReady, setServiceImagesReady] = useState(false);
  const [adventureImagesReady, setAdventureImagesReady] = useState(false);
  const adventureImagesRequested = useRef(false);
  const [cachedFeedAt, setCachedFeedAt] = useState<number | null>(null);
  const [query, setQuery] = useState('');
  const requestInFlight = useRef(false);

  // Keep remote discovery-image decoding out of the first interactive frame.
  // The local hero and all text/actions render immediately; service photos are
  // enabled after native interactions settle, and adventure photos only when
  // the user scrolls down to that section.
  useEffect(() => {
    let frame: number | null = null;
    const task = InteractionManager.runAfterInteractions(() => {
      frame = requestAnimationFrame(() => setServiceImagesReady(true));
    });
    return () => {
      task.cancel();
      if (frame !== null) cancelAnimationFrame(frame);
    };
  }, []);

  const onScroll = useCallback((event: NativeSyntheticEvent<NativeScrollEvent>) => {
    if (
      !adventureImagesRequested.current &&
      event.nativeEvent.contentOffset.y >= 420
    ) {
      adventureImagesRequested.current = true;
      setAdventureImagesReady(true);
    }
  }, []);

  const onRefresh = useCallback(async () => {
    if (requestInFlight.current) return;
    requestInFlight.current = true;
    setRefreshing(true);

    try {
      if (user?.public_id) {
        const cachedEntry = await userOfflineRepository.readHomeFeed(user.public_id);
        if (cachedEntry) {
          setCachedFeedAt(cachedEntry.storedAt);
        }
      }
    } catch {
      // Ignore cache read errors
    }

    setRefreshing(false);
    requestInFlight.current = false;
  }, [user?.public_id]);

  const openExplore = useCallback(() => {
    const trimmed = query.trim();
    if (trimmed) {
      router.push({ pathname: '/(tabs)/explore', params: { q: trimmed } } as any);
    } else {
      router.push('/(tabs)/explore' as any);
    }
  }, [query, router]);

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'left', 'right']}>
      <StatusBar barStyle="dark-content" />
      <ScrollView
        onScroll={onScroll}
        scrollEventThrottle={64}
        contentContainerStyle={styles.scrollContent}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={onRefresh}
            tintColor={homeDesign.primaryGreen}
            colors={[homeDesign.primaryGreen]}
          />
        }
        showsVerticalScrollIndicator={false}
        keyboardShouldPersistTaps="handled"
      >
        <HomeHeader />

        {(isOffline || offlineStorageError) ? (
          <View style={styles.offlineBanner}>
            <Text style={styles.offlineTitle}>
              {isOffline ? 'Offline mode' : 'Offline cache unavailable'}
            </Text>
            <Text style={styles.offlineText}>
              {cachedFeedAt
                ? 'Saved highlights from ' + new Date(cachedFeedAt).toLocaleString()
                : lastVerifiedAt
                ? 'Account last verified ' + new Date(lastVerifiedAt).toLocaleString()
                : (offlineStorageError || 'Reconnect to refresh your Pamoja information.')}
            </Text>
            <Text
              accessibilityRole="button"
              onPress={() => void retryRestoreSession()}
              style={styles.retryText}
            >
              Retry connection
            </Text>
          </View>
        ) : null}

        <View style={styles.heroWrap}>
          <HomeHeroBanner
            onExplorePress={openExplore}
            searchValue={query}
            onSearchChange={setQuery}
            onSearchSubmit={openExplore}
            onSearchFilterPress={openExplore}
          />
        </View>

        <HomeSectionHeader
          title="Explore Our Services"
          actionLabel="View all"
          onActionPress={openExplore}
        />

        <HomeServiceGrid loadImages={serviceImagesReady} />

        <WalletCard />

        <HomeSectionHeader
          title="Your Next Adventure"
          actionLabel="View Details"
          onActionPress={openExplore}
          style={styles.adventureHeader}
        />

        <AdventureFeed loadImages={adventureImagesReady} />
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: {
    flex: 1,
    backgroundColor: homeDesign.bgColor,
  },
  scrollContent: {
    paddingTop: 8,
    paddingBottom: 120,
  },
  heroWrap: {
    paddingHorizontal: 18,
  },
  adventureHeader: {
    marginTop: 24,
  },
  offlineBanner: {
    backgroundColor: homeDesign.heroBg,
    borderRadius: radii.lg,
    padding: spacing.lg,
    marginHorizontal: spacing.lg,
    marginBottom: spacing.md,
    gap: spacing.sm,
  },
  offlineTitle: {
    color: homeDesign.primaryGreen,
    fontSize: 13,
    fontWeight: '900',
  },
  offlineText: {
    color: homeDesign.textGray,
    fontSize: 11,
    lineHeight: 16,
  },
  retryText: {
    color: homeDesign.primaryGreen,
    fontSize: 12,
    fontWeight: '900',
    marginTop: spacing.xs,
  },
});
