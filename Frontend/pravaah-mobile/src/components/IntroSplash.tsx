import React, { useEffect, useState } from "react";
import { Animated, Easing, Image, StyleSheet, Text, View } from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import { SPLASH_BG, F } from "../lib/theme";

const SNAKE_LOGO = require("../../assets/logo-snake.png");

// Exact eye center in assets/logo-snake.png (0..1 normalized)
const EYE_NX = 792 / 1024;
const EYE_NY = 274 / 1024;

/**
 * 100% GPU-accelerated (useNativeDriver: true) animated splash:
 *  1) Feathered curtain reveals the EXACT snake logo smoothly from tail -> body -> head,
 *     with a glowing golden spark tracing the S-curve upward
 *  2) Eye ignites at the exact eye pixel with starlight glint + gold/cobalt ripples
 *  3) Smooth scale-fade into the Heartbeat screen
 */
export function IntroSplash({ onDone }: { onDone: () => void }) {
  const [reveal] = useState(() => new Animated.Value(0));
  const [eye] = useState(() => new Animated.Value(0));
  const [ripple] = useState(() => new Animated.Value(0));
  const [word] = useState(() => new Animated.Value(0));
  const [out] = useState(() => new Animated.Value(0));

  useEffect(() => {
    Animated.sequence([
      // Phase 1: Snake created smoothly from tail (bottom) to head (top)
      Animated.timing(reveal, {
        toValue: 1,
        duration: 1300,
        easing: Easing.inOut(Easing.cubic),
        useNativeDriver: true,
      }),
      // Phase 2: Eye ignites + ripples expand + wordmark glides in
      Animated.parallel([
        Animated.sequence([
          Animated.timing(eye, { toValue: 1, duration: 280, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
          Animated.timing(eye, { toValue: 0.55, duration: 300, easing: Easing.inOut(Easing.quad), useNativeDriver: true }),
          Animated.timing(eye, { toValue: 0.92, duration: 220, easing: Easing.out(Easing.quad), useNativeDriver: true }),
        ]),
        Animated.timing(ripple, {
          toValue: 1,
          duration: 850,
          easing: Easing.out(Easing.cubic),
          useNativeDriver: true,
        }),
        Animated.timing(word, {
          toValue: 1,
          duration: 500,
          delay: 120,
          easing: Easing.out(Easing.back(1.2)),
          useNativeDriver: true,
        }),
      ]),
      Animated.delay(220),
      // Phase 3: Smooth exit into Heartbeat
      Animated.timing(out, {
        toValue: 1,
        duration: 380,
        easing: Easing.in(Easing.cubic),
        useNativeDriver: true,
      }),
    ]).start(() => onDone());
  }, [reveal, eye, ripple, word, out, onDone]);

  const W = 260;
  const eyeX = EYE_NX * W;
  const eyeY = EYE_NY * W;

  // Spark glides along the S-curve from tail (bottom-right) -> coil (left) -> chest -> head/eye
  const sparkX = reveal.interpolate({
    inputRange: [0, 0.28, 0.58, 0.82, 1],
    outputRange: [0.76 * W, 0.24 * W, 0.58 * W, 0.52 * W, eyeX],
  });
  const sparkY = reveal.interpolate({
    inputRange: [0, 0.28, 0.58, 0.82, 1],
    outputRange: [0.90 * W, 0.64 * W, 0.48 * W, 0.30 * W, eyeY],
  });
  const sparkOpacity = reveal.interpolate({
    inputRange: [0, 0.08, 0.9, 1],
    outputRange: [0, 0.95, 0.85, 0],
  });

  return (
    <Animated.View
      pointerEvents="none"
      style={[
        StyleSheet.absoluteFill,
        {
          backgroundColor: SPLASH_BG,
          alignItems: "center",
          justifyContent: "center",
          zIndex: 99,
          opacity: out.interpolate({ inputRange: [0, 1], outputRange: [1, 0] }),
        },
      ]}
    >
      <Animated.View
        style={{
          width: W,
          height: W,
          transform: [
            { scale: out.interpolate({ inputRange: [0, 1], outputRange: [1, 1.16] }) },
          ],
        }}
      >
        {/* Exact snake logo */}
        <Image source={SNAKE_LOGO} style={{ width: W, height: W }} resizeMode="contain" />

        {/* Feathered curtain sliding upward from tail -> head to organically reveal the snake */}
        <Animated.View
          style={{
            position: "absolute",
            left: -12,
            right: -12,
            top: 0,
            height: W + 90,
            transform: [
              { translateY: reveal.interpolate({ inputRange: [0, 1], outputRange: [0, -(W + 90)] }) },
            ],
          }}
        >
          <View style={{ flex: 1, backgroundColor: SPLASH_BG }} />
          <LinearGradient
            colors={[SPLASH_BG, "rgba(0,4,46,0.85)", "rgba(0,4,46,0)"]}
            style={{ height: 84, width: "100%" }}
          />
        </Animated.View>

        {/* Luminous leading energy spark tracing from tail to head */}
        <Animated.View
          style={{
            position: "absolute",
            left: -18,
            top: -18,
            width: 36,
            height: 36,
            borderRadius: 18,
            backgroundColor: "rgba(255, 201, 60, 0.32)",
            alignItems: "center",
            justifyContent: "center",
            opacity: sparkOpacity,
            transform: [{ translateX: sparkX }, { translateY: sparkY }],
          }}
        >
          <View style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: "#FFF4D6" }} />
        </Animated.View>

        {/* Phase 2: Expanding gold + cobalt ripples from exact eye center */}
        <Animated.View
          style={{
            position: "absolute",
            left: eyeX - 70,
            top: eyeY - 70,
            width: 140,
            height: 140,
            borderRadius: 70,
            borderWidth: 2.5,
            borderColor: "#FFC93C",
            opacity: ripple.interpolate({ inputRange: [0, 0.2, 1], outputRange: [0, 0.85, 0] }),
            transform: [{ scale: ripple.interpolate({ inputRange: [0, 1], outputRange: [0.12, 1.45] }) }],
          }}
        />
        <Animated.View
          style={{
            position: "absolute",
            left: eyeX - 95,
            top: eyeY - 95,
            width: 190,
            height: 190,
            borderRadius: 95,
            borderWidth: 2,
            borderColor: "#3D6BFF",
            opacity: ripple.interpolate({ inputRange: [0, 0.18, 1], outputRange: [0, 0.65, 0] }),
            transform: [{ scale: ripple.interpolate({ inputRange: [0, 1], outputRange: [0.1, 1.55] }) }],
          }}
        />

        {/* Phase 2: Eye ignition glow + 4-point starlight cross-glint */}
        <Animated.View
          style={{
            position: "absolute",
            left: eyeX - 38,
            top: eyeY - 38,
            width: 76,
            height: 76,
            alignItems: "center",
            justifyContent: "center",
            opacity: eye,
            transform: [{ scale: eye.interpolate({ inputRange: [0, 1], outputRange: [0.2, 1.15] }) }],
          }}
        >
          <View style={{ position: "absolute", width: 58, height: 58, borderRadius: 29, backgroundColor: "rgba(255, 201, 60, 0.28)" }} />
          <View style={{ position: "absolute", width: 28, height: 28, borderRadius: 14, backgroundColor: "rgba(255, 232, 150, 0.6)" }} />
          <View style={{ position: "absolute", width: 54, height: 3, borderRadius: 2, backgroundColor: "#FFF8DC" }} />
          <View style={{ position: "absolute", width: 3, height: 54, borderRadius: 2, backgroundColor: "#FFF8DC" }} />
          <View style={{ position: "absolute", width: 30, height: 2, borderRadius: 1, backgroundColor: "#FFC93C", transform: [{ rotate: "45deg" }] }} />
          <View style={{ position: "absolute", width: 30, height: 2, borderRadius: 1, backgroundColor: "#FFC93C", transform: [{ rotate: "-45deg" }] }} />
          <View style={{ width: 11, height: 11, borderRadius: 6, backgroundColor: "#FFFFFF" }} />
        </Animated.View>
      </Animated.View>

      <Animated.View
        style={{
          position: "absolute",
          bottom: "22%",
          alignItems: "center",
          opacity: word,
          transform: [{ translateY: word.interpolate({ inputRange: [0, 1], outputRange: [20, 0] }) }],
        }}
      >
        <Text style={{ fontFamily: F.b, fontSize: 34, color: "#EEF1FF", letterSpacing: -1 }}>pravaah</Text>
        <Text style={{ fontFamily: F.m, fontSize: 11.5, color: "#FFC93C", letterSpacing: 3.2, marginTop: 4 }}>
          HEARTBEAT · STATS · FLOW
        </Text>
      </Animated.View>
    </Animated.View>
  );
}
