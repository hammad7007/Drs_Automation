import { Suspense } from "react";

import PostsScreen from "@/components/posts-screen";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <PostsScreen />
    </Suspense>
  );
}
