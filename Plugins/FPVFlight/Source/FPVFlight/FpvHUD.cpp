// Copyright (c) 2026 Owen Webb — github.com/OwenTWebb/fpv-sim-unreal (MIT License)
// Derived from OwenTWebb/fpv-sim-unreal (MIT), ported for FPVWar 2026-12
//
// 移植说明: 删除了遥控器校准页与设置菜单页 (本插件无手柄输入、无游戏内菜单), 状态行与帮助行改成键盘+鼠标提示;
// 其余 OSD 元素 (电压/电流/计时/速度/高度/油门/人工地平线/杆量/警告) 与上游一致。
#include "FpvHUD.h"
#include "FpvQuadPawn.h"
#include "CanvasItem.h"
#include "Engine/Canvas.h"
#include "Engine/Engine.h"
#include "EngineUtils.h"

void AFpvHUD::Txt(const FString& S, float X, float Y, const FLinearColor& C, float Scale, bool bCentre)
{
	FCanvasTextItem T(FVector2D(X, Y), FText::FromString(S), GEngine->GetMediumFont(), C);
	T.Scale = FVector2D(FMath::Max(Scale, 0.9f) * U * 1.4f);
	T.bOutlined = true; T.OutlineColor = FLinearColor(0, 0, 0, 0.9f);
	T.bCentreX = bCentre;
	Canvas->DrawItem(T);
}

void AFpvHUD::DrawHUD()
{
	Super::DrawHUD();
	AFpvQuadPawn* Q = nullptr;
	TActorIterator<AFpvQuadPawn> It(GetWorld());
	if (It) Q = *It;
	if (!Q || !Canvas) return;
	const float W = Canvas->SizeX, H = Canvas->SizeY, Cx = W * 0.5f, Cy = H * 0.5f;
	U = H / 1080.f;
	const fpv::QuadSim& S = Q->Sim;
	const FLinearColor White(1, 1, 1), Warn(1.f, 0.85f, 0.2f), Red(1.f, 0.3f, 0.25f), Green(0.4f, 1.f, 0.5f), Dim(0.8f, 0.85f, 0.9f, 0.8f);
	const double Now = GetWorld()->GetRealTimeSeconds();
	const bool bBlink = FMath::Fmod(Now, 0.8) < 0.5;

	// ---- clean recording view: nothing but the data credits
	if (Q->bCleanView)
	{
		return;
	}

	// ---- crosshair and artificial horizon (FPV view only)
	if (Q->CamMode == AFpvQuadPawn::CamFpv)
	{
		DrawLine(Cx - 14 * U, Cy, Cx + 14 * U, Cy, White, 2.f); DrawLine(Cx, Cy - 8 * U, Cx, Cy + 8 * U, White, 2.f);
		// horizon: where the true horizon sits in the camera image (pinhole projection), clamped to the middle of the screen
		const float Roll = FMath::DegreesToRadians(S.RollDeg());
		const float Focal = Cx / FMath::Tan(FMath::DegreesToRadians(Q->CamFovDeg * 0.5f));
		const float Elev = FMath::DegreesToRadians(FMath::Clamp(float(S.PitchDeg()) + Q->CamUptiltDeg, -60.f, 60.f));
		const float Off = FMath::Clamp(Focal * FMath::Tan(Elev), -H * 0.3f, H * 0.3f);
		const FVector2D Dir(FMath::Cos(Roll), -FMath::Sin(Roll)), Nrm(-Dir.Y, Dir.X);
		const FVector2D Ctr = FVector2D(Cx, Cy) + Nrm * Off;
		const float Len = 130 * U;
		DrawLine(Ctr.X - Dir.X * Len, Ctr.Y - Dir.Y * Len, Ctr.X - Dir.X * Len * 0.3f, Ctr.Y - Dir.Y * Len * 0.3f, Dim, 2.f);
		DrawLine(Ctr.X + Dir.X * Len * 0.3f, Ctr.Y + Dir.Y * Len * 0.3f, Ctr.X + Dir.X * Len, Ctr.Y + Dir.Y * Len, Dim, 2.f);
	}

	// ---- corners
	const float M = 40 * U;
	const double Cell = S.voltage / S.P.batteryCells;
	const FLinearColor BattC = Cell < 3.3 ? Red : Cell < 3.5 ? Warn : White;
	Txt(FString::Printf(TEXT("%.1fV  %.2fV"), S.voltage, Cell), M, M, BattC);
	Txt(FString::Printf(TEXT("%3.0fA   %4.0fmAh"), S.current, S.mahUsed), M, M + 32 * U, White);
	const int32 Secs = int32(Q->FlightTime);
	Txt(FString::Printf(TEXT("%d:%02d"), Secs / 60, Secs % 60), W - M - 90 * U, M, White);
	Txt(FString::Printf(TEXT("%.0f fps  phys %.2f ms"), Q->Fps, Q->PhysMs), W - M - 260 * U, M + 32 * U, Dim, 0.7f);
	const double Spd = fpv::Len(S.vel) * 3.6;
	const double Alt = S.pos.z - Q->StartCm.Z / 100.0 + Q->AirStartM;   // above the ground at the start point
	Txt(FString::Printf(TEXT("%3.0f KM/H"), Spd), M, H - M - 64 * U, White);
	Txt(FString::Printf(TEXT("ALT %4.1f M"), Alt), M, H - M - 32 * U, White);
	Txt(FString::Printf(TEXT("THR %3.0f%%"), Q->In.throttle * 100.0), W - M - 150 * U, H - M - 32 * U, White);
	if (Q->CamMode != AFpvQuadPawn::CamFpv)
	{
		const TCHAR* Label = Q->CamMode == AFpvQuadPawn::CamChase ? TEXT("CHASE CAM [V]")
		                 : Q->CamMode == AFpvQuadPawn::CamWpn   ? TEXT("WPN CAM [V]") : TEXT("LINE OF SIGHT [V]");
		Txt(Label, Cx, M, Dim, 0.9f, true);
	}

	// ---- status / warnings (bottom centre); ARMED shows briefly, warnings blink
	FString Status; FLinearColor SC = White; bool bWarn = false;
	if (S.crashed) { Status = TEXT("CRASH - R 上锁再解锁 (G 复位)"); SC = Red; bWarn = true; }
	else if (S.armed && S.turtle) { Status = TEXT("TURTLE - 把杆推向要抬起的一侧, 翻正后上锁"); SC = Warn; }
	else if (!S.armed && Q->In.turtle) { Status = TEXT("TURTLE 模式 - 按 R 解锁即翻正"); SC = Warn; bWarn = true; }
	else if (S.armed) { Status = Q->FlightTime < 1.5 ? TEXT("ARMED") : TEXT(""); SC = Green; }
	else if (Q->In.armed && Q->In.throttle > 0.05) { Status = TEXT("油门未归零 - 无法解锁 (S 降油门)"); SC = Warn; bWarn = true; }
	else Status = TEXT("DISARMED - R 解锁");
	if (!Status.IsEmpty() && (!bWarn || bBlink)) Txt(Status, Cx, H - M - 110 * U, SC, 1.1f, true);
	if (Cell < 3.3 && S.armed && bBlink) Txt(TEXT("LAND NOW - BATTERY"), Cx, Cy + 120 * U, Red, 1.1f, true);

	// ---- notices and help
	if (Now - Q->NoticeTime < 4.0) Txt(Q->Notice, Cx, Cy - 200 * U, Warn, 1.0f, true);
	if (Now < 20.0) Txt(TEXT("R 解锁  G 复位  W/S 油门  A/D 横滚  ↑↓/鼠标 俯仰  Q/E/鼠标 偏航  T turtle  V 相机  H 杆量  O 无OSD  F5/F9 读/存设置"), Cx, H - M - 150 * U, Dim, 0.75f, true);

	// ---- stick overlay (mode 2: left = yaw / throttle, right = roll / pitch)
	if (Q->bShowSticks)
	{
		const float B = 70 * U, Y0 = H - M - B;
		auto Box = [&](float X0, float sx, float sy)
		{
			DrawRect(FLinearColor(0, 0, 0, 0.35f), X0, Y0, B, B);
			DrawRect(White, X0 + (sx * 0.5f + 0.5f) * B - 4 * U, Y0 + (0.5f - sy * 0.5f) * B - 4 * U, 8 * U, 8 * U);
		};
		Box(Cx - B - 10 * U, float(Q->In.yaw), float(Q->In.throttle * 2.0 - 1.0));
		Box(Cx + 10 * U, float(Q->In.roll), float(Q->In.pitch));
	}
}
