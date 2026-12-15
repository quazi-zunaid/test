"use client";
import { useState } from "react";
import Link from "next/link";
import { ArrowRight, ChartNoAxesCombined, LockKeyhole } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { api, readable } from "../lib/api";
import { destination, type User } from "../lib/contracts";
import { Brand, Button, Password } from "./ui";
const credentials = z.object({
  email: z.email("Enter a valid email."),
  password: z.string().min(1, "Enter your password."),
});
const change = z
  .object({
    currentPassword: z.string().min(1),
    newPassword: z.string().min(10, "Use at least 10 characters."),
    confirm: z.string(),
  })
  .refine((v) => v.newPassword === v.confirm, {
    path: ["confirm"],
    message: "Passwords must match.",
  });
function Rotation() {
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<z.infer<typeof change>>({ resolver: zodResolver(change) });
  const [error, set] = useState("");
  return (
    <form
      onSubmit={handleSubmit(async ({ currentPassword, newPassword }) => {
        try {
          await api("/auth/change-password", "POST", {
            currentPassword,
            newPassword,
          });
          location.replace("/");
        } catch (e) {
          set(readable(e));
        }
      })}
    >
      <Password
        label="Temporary password"
        autoComplete="current-password"
        {...register("currentPassword")}
        error={errors.currentPassword?.message}
      />
      <Password
        label="New password"
        autoComplete="new-password"
        {...register("newPassword")}
        error={errors.newPassword?.message}
      />
      <Password
        label="Confirm new password"
        autoComplete="new-password"
        {...register("confirm")}
        error={errors.confirm?.message}
      />
      {error && <small role="alert">{error}</small>}
      <Button busy={isSubmitting}>
        Update password
        <ArrowRight />
      </Button>
    </form>
  );
}
export function Auth({
  admin = false,
  rotate = false,
  fixture,
  expired = false,
}: {
  admin?: boolean;
  rotate?: boolean;
  fixture: boolean;
  expired?: boolean;
}) {
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<z.infer<typeof credentials>>({
    resolver: zodResolver(credentials),
  });
  const [error, set] = useState("");
  return (
    <main className="login">
      <section>
        <Brand />
        <div className="login-box">
          <div className="eyebrow">
            {rotate
              ? "Account security"
              : admin
                ? "Platform administration"
                : "Client intelligence"}
          </div>
          <h1>
            {rotate
              ? "Set your password"
              : admin
                ? "Admin sign in"
                : "Welcome back"}
          </h1>
          <p>
            {rotate
              ? "Replace your temporary password to continue."
              : "Sign in to your " +
                (admin ? "platform console." : "business workspace.")}
          </p>
          {expired && (
            <div className="issue">Your session expired. Sign in again.</div>
          )}
          {rotate ? (
            <Rotation />
          ) : (
            <>
              <form
                noValidate
                onSubmit={handleSubmit(async (values) => {
                  set("");
                  try {
                    const user = await api<User>("/auth/login", "POST", values);
                    location.replace(destination(user));
                  } catch (e) {
                    set(readable(e));
                  }
                })}
              >
                <label>
                  Work email
                  <input
                    type="email"
                    autoComplete="username"
                    placeholder="you@company.com"
                    {...register("email")}
                  />
                  {errors.email && (
                    <small role="alert">{errors.email.message}</small>
                  )}
                </label>
                <Password
                  label="Password"
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  {...register("password")}
                  error={errors.password?.message}
                />
                {error && <small role="alert">{error}</small>}
                <Button busy={isSubmitting}>
                  Sign in
                  <ArrowRight />
                </Button>
              </form>
              <Link
                className="login-link"
                href={admin ? "/login" : "/admin/login"}
              >
                {admin ? "Client workspace sign in" : "Platform admin sign in"}{" "}
                <ArrowRight />
              </Link>
            </>
          )}
          {fixture && (
            <aside>
              <LockKeyhole />
              Development fixtures · Use demo accounts only
            </aside>
          )}
        </div>
        <p className="fine">StockSense AI · Inventory intelligence</p>
      </section>
      <section className="login-art">
        <div className="art-inner">
          <div className="eyebrow">
            <ChartNoAxesCombined /> StockSense Intelligence
          </div>
          <h2>
            See demand coming.
            <br />
            Plan stock with clarity.
          </h2>
          <p>
            Connect regional events, sales evidence and inventory in one
            workspace.
          </p>
          <svg viewBox="0 0 560 275" aria-hidden="true">
            {Array.from({ length: 26 }, (_, i) => (
              <path
                key={i}
                d="M0 195 C90 190 100 48 205 105 S310 235 415 103 S530 45 570 18"
                transform={"translate(0 " + i * 3 + ")"}
                fill="none"
                stroke={i === 0 ? "#d3e7ff" : "#9ca4ff"}
                strokeOpacity={1 - i / 30}
                strokeWidth={i === 0 ? 2 : 1}
              />
            ))}
            <circle cx="205" cy="105" r="7" fill="white" />
            <circle cx="415" cy="103" r="7" fill="white" />
          </svg>
        </div>
      </section>
    </main>
  );
}
