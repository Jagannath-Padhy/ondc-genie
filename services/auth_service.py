"""Authentication Service for OTP-based login"""

import logging
import random
import string
from typing import Dict, Any, Optional
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class AuthService:
    """Service for handling authentication"""
    
    def __init__(self):
        """Initialize auth service"""
        # For POC, using in-memory storage for OTPs
        # In production, this would be Redis with TTL
        self.active_otps = {}  # phone_number -> {"otp": str, "expires_at": datetime}
        self.otp_length = 6
        self.otp_expiry_minutes = 5
        
        logger.info("Auth Service initialized")
    
    async def initialize(self):
        """Initialize auth service"""
        logger.info("✅ Auth Service initialized successfully")
    
    async def generate_otp(self, phone_number: str) -> str:
        """Generate OTP for phone number"""
        try:
            # Clean phone number
            cleaned_phone = self._clean_phone_number(phone_number)
            
            if not self._validate_phone_number(cleaned_phone):
                raise ValueError("Invalid phone number format")
            
            # Generate random OTP
            otp = self._generate_random_otp()
            
            # Set expiry time
            expires_at = datetime.now() + timedelta(minutes=self.otp_expiry_minutes)
            
            # Store OTP
            self.active_otps[cleaned_phone] = {
                "otp": otp,
                "expires_at": expires_at,
                "attempts": 0,
                "generated_at": datetime.now()
            }
            
            logger.info(f"Generated OTP for {cleaned_phone}: {otp} (expires in {self.otp_expiry_minutes}min)")
            
            # In production, send SMS here
            await self._send_sms(cleaned_phone, otp)
            
            return otp
            
        except Exception as e:
            logger.error(f"Error generating OTP: {e}")
            raise
    
    async def verify_otp(self, phone_number: str, otp: str) -> Dict[str, Any]:
        """Verify OTP for phone number"""
        try:
            # Clean inputs
            cleaned_phone = self._clean_phone_number(phone_number)
            cleaned_otp = otp.strip()
            
            # Check if OTP exists
            if cleaned_phone not in self.active_otps:
                return {
                    "success": False,
                    "error": "No OTP found for this number",
                    "error_code": "OTP_NOT_FOUND"
                }
            
            otp_data = self.active_otps[cleaned_phone]
            
            # Check if OTP expired
            if datetime.now() > otp_data["expires_at"]:
                # Clean up expired OTP
                del self.active_otps[cleaned_phone]
                return {
                    "success": False,
                    "error": "OTP has expired",
                    "error_code": "OTP_EXPIRED"
                }
            
            # Check attempt limit
            if otp_data["attempts"] >= 3:
                # Clean up after max attempts
                del self.active_otps[cleaned_phone]
                return {
                    "success": False,
                    "error": "Too many incorrect attempts",
                    "error_code": "MAX_ATTEMPTS_EXCEEDED"
                }
            
            # Verify OTP
            if cleaned_otp == otp_data["otp"]:
                # OTP is correct
                del self.active_otps[cleaned_phone]
                logger.info(f"OTP verified successfully for {cleaned_phone}")
                
                return {
                    "success": True,
                    "message": "OTP verified successfully",
                    "user_id": f"user_{cleaned_phone}"
                }
            else:
                # Incorrect OTP
                otp_data["attempts"] += 1
                remaining_attempts = 3 - otp_data["attempts"]
                
                logger.warning(f"Incorrect OTP for {cleaned_phone}. Attempts: {otp_data['attempts']}/3")
                
                return {
                    "success": False,
                    "error": f"Incorrect OTP. {remaining_attempts} attempts remaining",
                    "error_code": "INCORRECT_OTP",
                    "remaining_attempts": remaining_attempts
                }
            
        except Exception as e:
            logger.error(f"Error verifying OTP: {e}")
            return {
                "success": False,
                "error": "Internal error during OTP verification",
                "error_code": "INTERNAL_ERROR"
            }
    
    async def resend_otp(self, phone_number: str) -> Dict[str, Any]:
        """Resend OTP for phone number"""
        try:
            cleaned_phone = self._clean_phone_number(phone_number)
            
            # Check if recent OTP exists
            if cleaned_phone in self.active_otps:
                otp_data = self.active_otps[cleaned_phone]
                
                # Check if it's too soon to resend (prevent spam)
                time_since_last = datetime.now() - otp_data["generated_at"]
                if time_since_last.total_seconds() < 30:  # 30 second cooldown
                    return {
                        "success": False,
                        "error": "Please wait before requesting a new OTP",
                        "error_code": "COOLDOWN_ACTIVE",
                        "wait_seconds": 30 - int(time_since_last.total_seconds())
                    }
            
            # Generate new OTP
            new_otp = await self.generate_otp(cleaned_phone)
            
            return {
                "success": True,
                "message": "New OTP sent successfully",
                "otp": new_otp  # For POC only, don't return in production
            }
            
        except Exception as e:
            logger.error(f"Error resending OTP: {e}")
            return {
                "success": False,
                "error": "Failed to send OTP",
                "error_code": "SEND_FAILED"
            }
    
    async def get_otp_status(self, phone_number: str) -> Dict[str, Any]:
        """Get status of OTP for phone number"""
        try:
            cleaned_phone = self._clean_phone_number(phone_number)
            
            if cleaned_phone not in self.active_otps:
                return {"status": "no_otp", "message": "No OTP found"}
            
            otp_data = self.active_otps[cleaned_phone]
            
            # Check if expired
            if datetime.now() > otp_data["expires_at"]:
                del self.active_otps[cleaned_phone]
                return {"status": "expired", "message": "OTP has expired"}
            
            # Calculate remaining time
            remaining_seconds = (otp_data["expires_at"] - datetime.now()).total_seconds()
            
            return {
                "status": "active",
                "attempts_used": otp_data["attempts"],
                "max_attempts": 3,
                "remaining_seconds": int(remaining_seconds),
                "generated_at": otp_data["generated_at"].isoformat()
            }
            
        except Exception as e:
            logger.error(f"Error getting OTP status: {e}")
            return {"status": "error", "message": str(e)}
    
    def _clean_phone_number(self, phone_number: str) -> str:
        """Clean and format phone number"""
        # Remove all non-digit characters
        cleaned = ''.join(filter(str.isdigit, phone_number))
        
        # Handle Indian phone numbers
        if cleaned.startswith('91') and len(cleaned) == 12:
            # Remove country code
            cleaned = cleaned[2:]
        elif cleaned.startswith('0') and len(cleaned) == 11:
            # Remove leading 0
            cleaned = cleaned[1:]
        
        return cleaned
    
    def _validate_phone_number(self, phone_number: str) -> bool:
        """Validate phone number format"""
        # Basic validation for Indian phone numbers
        if len(phone_number) != 10:
            return False
        
        # Should start with 6, 7, 8, or 9
        if not phone_number.startswith(('6', '7', '8', '9')):
            return False
        
        return True
    
    def _generate_random_otp(self) -> str:
        """Generate random OTP"""
        # For POC, use simple random digits
        # In production, use cryptographically secure random
        return ''.join(random.choices(string.digits, k=self.otp_length))
    
    async def _send_sms(self, phone_number: str, otp: str) -> bool:
        """Send SMS with OTP (mock implementation)"""
        try:
            # Mock SMS sending
            # In production, integrate with SMS gateway like Twilio, AWS SNS, etc.
            
            message = f"Your OTP for ONDC shopping is: {otp}. Valid for {self.otp_expiry_minutes} minutes. Do not share this with anyone."
            
            logger.info(f"[MOCK SMS] To: {phone_number}, Message: {message}")
            
            # Simulate SMS delay
            import asyncio
            await asyncio.sleep(0.1)
            
            return True
            
        except Exception as e:
            logger.error(f"Error sending SMS: {e}")
            return False
    
    async def cleanup_expired_otps(self):
        """Clean up expired OTPs from memory"""
        try:
            current_time = datetime.now()
            expired_phones = []
            
            for phone, otp_data in self.active_otps.items():
                if current_time > otp_data["expires_at"]:
                    expired_phones.append(phone)
            
            for phone in expired_phones:
                del self.active_otps[phone]
            
            if expired_phones:
                logger.info(f"Cleaned up {len(expired_phones)} expired OTPs")
            
        except Exception as e:
            logger.error(f"Error cleaning up expired OTPs: {e}")
    
    async def get_auth_stats(self) -> Dict[str, Any]:
        """Get authentication statistics"""
        try:
            active_otps = len(self.active_otps)
            
            # Calculate attempt statistics
            total_attempts = sum(data["attempts"] for data in self.active_otps.values())
            
            return {
                "active_otps": active_otps,
                "total_attempts": total_attempts,
                "otp_expiry_minutes": self.otp_expiry_minutes,
                "max_attempts_per_otp": 3
            }
            
        except Exception as e:
            logger.error(f"Error getting auth stats: {e}")
            return {"error": str(e)}
    
    async def revoke_otp(self, phone_number: str) -> bool:
        """Revoke/invalidate OTP for phone number"""
        try:
            cleaned_phone = self._clean_phone_number(phone_number)
            
            if cleaned_phone in self.active_otps:
                del self.active_otps[cleaned_phone]
                logger.info(f"Revoked OTP for {cleaned_phone}")
                return True
            
            return False
            
        except Exception as e:
            logger.error(f"Error revoking OTP: {e}")
            return False
    
    async def close(self):
        """Close auth service"""
        # Clean up all active OTPs
        self.active_otps.clear()
        logger.info("Auth Service closed")