import React from 'react';
import { View, Text, TouchableOpacity, StyleSheet } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';
import { Ionicons } from '@expo/vector-icons';
import { useRouter } from 'expo-router';
import { homeDesign } from '../../theme/tokens';

export const WalletCard = ({
  fontFamily,
  loading = false,
  subtitle,
}: {
  fontFamily?: string;
  loading?: boolean;
  subtitle?: string;
}) => {
  const router = useRouter();

  if (loading) {
    return (
      <View style={styles.wrapper} accessible accessibilityLabel="Loading wallet panel">
        <View style={styles.loadingBanner}>
          <View style={styles.left}>
            <View style={styles.loadingIcon} />
            <View style={styles.loadingTextWrap}>
              <View style={styles.loadingTitle} />
              <View style={styles.loadingSubtitle} />
            </View>
          </View>
          <View style={styles.loadingAction} />
        </View>
      </View>
    );
  }

  return (
    <View style={styles.wrapper}>
      <TouchableOpacity
        activeOpacity={0.9}
        style={styles.banner}
        onPress={() => router.push('/(tabs)/wallet' as any)}
        accessibilityRole="button"
        accessibilityLabel="Open your Pamoja wallet"
        hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
      >
        <LinearGradient
          colors={['#0F5227', '#04210F'] as const}
          start={{ x: 0, y: 0 }}
          end={{ x: 1, y: 1 }}
          style={styles.bannerFill}
        />
        <View style={styles.left}>
          <View style={styles.iconBox}>
            <Ionicons name="wallet" size={22} color="#09381B" />
          </View>
          <View style={styles.textWrap}>
            <Text style={[styles.title, fontFamily ? { fontFamily } : undefined]}>Your Pamoja Wallet</Text>
            <Text style={[styles.subtitle, fontFamily ? { fontFamily } : undefined]}>
              {subtitle ?? 'Pay, book and enjoy more'}
            </Text>
          </View>
        </View>
        <TouchableOpacity
          style={styles.topUp}
          onPress={() => router.push('/(tabs)/wallet' as any)}
          accessibilityRole="button"
          accessibilityLabel="Top up your wallet"
          hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
        >
          <Text style={[styles.topUpText, fontFamily ? { fontFamily } : undefined]}>Top Up</Text>
          <Ionicons name="arrow-forward" size={14} color="#09381B" />
        </TouchableOpacity>
      </TouchableOpacity>
    </View>
  );
};

const styles = StyleSheet.create({
  wrapper: {
    marginHorizontal: 20,
    marginTop: 20,
    elevation: 6,
    shadowColor: '#09381B',
    shadowOffset: { width: 0, height: 6 },
    shadowOpacity: 0.2,
    shadowRadius: 10,
  },
  loadingBanner: {
    minHeight: 74,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: 16,
    borderRadius: 16,
    backgroundColor: '#174B32',
  },
  loadingIcon: {
    width: 42,
    height: 42,
    borderRadius: 12,
    backgroundColor: 'rgba(242, 178, 26, 0.32)',
  },
  loadingTextWrap: {
    marginLeft: 12,
    flex: 1,
    minWidth: 0,
    gap: 7,
  },
  loadingTitle: {
    height: 11,
    width: '76%',
    maxWidth: 150,
    borderRadius: 6,
    backgroundColor: 'rgba(255,255,255,0.46)',
  },
  loadingSubtitle: {
    height: 8,
    width: '58%',
    maxWidth: 112,
    borderRadius: 5,
    backgroundColor: 'rgba(255,255,255,0.25)',
  },
  loadingAction: {
    width: 76,
    height: 32,
    borderRadius: 20,
    backgroundColor: 'rgba(242, 178, 26, 0.42)',
  },
  banner: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: 16,
    borderRadius: 16,
    backgroundColor: '#0A4222',
    overflow: 'hidden',
  },
  bannerFill: {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    borderRadius: 16,
  },
  left: {
    flexDirection: 'row',
    alignItems: 'center',
    flex: 1,
    minWidth: 0,
  },
  iconBox: {
    width: 42,
    height: 42,
    borderRadius: 12,
    backgroundColor: homeDesign.goldAccent,
    justifyContent: 'center',
    alignItems: 'center',
  },
  textWrap: {
    marginLeft: 12,
    flex: 1,
    minWidth: 0,
  },
  title: {
    color: '#FFFFFF',
    fontSize: 14,
    fontWeight: 'bold',
  },
  subtitle: {
    color: '#E5E7EB',
    fontSize: 10,
    marginTop: 2,
  },
  topUp: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: homeDesign.goldAccent,
    paddingVertical: 8,
    paddingHorizontal: 14,
    borderRadius: 20,
    gap: 4,
  },
  topUpText: {
    color: '#09381B',
    fontSize: 11,
    fontWeight: 'bold',
  },
});

export default WalletCard;
