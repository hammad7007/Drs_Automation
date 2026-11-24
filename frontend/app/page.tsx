import { redirect } from "next/navigation";

export default function Home() {
  redirect("/dashboard"); // the app shell sends signed-out visitors to /login
}
